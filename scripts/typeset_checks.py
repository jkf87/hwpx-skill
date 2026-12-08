"""Generator-independent checks on a built HWPX: structure, print, numbers.

Three levels, by how sure the check can be:

  block   Hancom cannot open or lay out the file.            -> gate error
  fix     A reader sees a defect on the page.                -> gate warning
  review  It may be intended; a person decides.              -> recorded only

Called from package_inspection.inspect_package so the package is read once.

The rules are adapted from yoorrard/hangeul-gosu (MIT): tools/lint_hwpx.py,
lint_lines.py, check_print.py, check_design.py, check_numbers.py and
check_official.py. See THIRD_PARTY_NOTICES.md.
"""

from __future__ import annotations

import colorsys
import io
import re
import struct

NS = {
    "hp": "http://www.hancom.co.kr/hwpml/2011/paragraph",
    "hh": "http://www.hancom.co.kr/hwpml/2011/head",
    "hc": "http://www.hancom.co.kr/hwpml/2011/core",
}
HP = "{%s}" % NS["hp"]
HH = "{%s}" % NS["hh"]
HC = "{%s}" % NS["hc"]
MM = 7200 / 25.4

NARROW_CELL_MM = 6.0
SEAM_MIN_MM, SEAM_MAX_MM = 0.3, 4.0
CONTRAST_FIX, CONTRAST_REVIEW = 3.0, 4.5
SMALL_TEXT_PT = 7.5
DPI_FIX, DPI_REVIEW = 100, 150
STRETCH_LIMIT = 0.03
MAX_FONT_FAMILIES = 4
MAX_HUES = 5

_TOTAL_LABEL = re.compile(r"^(합\s?계|총\s?계|총합|계|합)$")
# ▲ marks an increase. Decrease or a negative amount: - − △ ▽ ▼
_NEGATIVE = "-−△▽▼"
_NUMBER = re.compile(
    r"^[-−△▽▼▲+]?\s?(\d[\d,]*(?:\.\d+)?)\s?(?:%|원|천\s?원|명|건|개|회|시간|점)?$"
)
# Columns whose rows are not added up: rates, averages, scores, unit prices.
_NOT_ADDITIVE = re.compile(r"%|률|율|비율|비중|평균|점수|지수|단가|증감")
_HEADCOUNT = re.compile(r"(\d[\d,]*)\s?명\s?\(\s?(\d+(?:\.\d+)?)\s?%\s?\)")
_KOREAN_ORDER = "가나다라마바사아자차카타파하"
_MARKERS = (
    ("1.", re.compile(r"^(\d{1,2})\.\s(?!\d{1,2}\.)")),
    ("가.", re.compile(r"^([" + _KOREAN_ORDER + r"])\.\s")),
    ("1)", re.compile(r"^(\d{1,2})\)\s")),
    ("가)", re.compile(r"^([" + _KOREAN_ORDER + r"])\)\s")),
    ("(1)", re.compile(r"^\((\d{1,2})\)\s")),
    ("(가)", re.compile(r"^\(([" + _KOREAN_ORDER + r"])\)\s")),
    ("①", re.compile(r"^([①-⑳])\s?")),
)


def _rgb(value: str | None):
    if not value or not re.fullmatch(r"#[0-9A-Fa-f]{6}", value):
        return None
    return tuple(int(value[i : i + 2], 16) for i in (1, 3, 5))


def _luminance(rgb) -> float:
    def channel(c):
        c /= 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (channel(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b) -> float:
    high, low = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def _gray(rgb) -> float:
    return 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]


def _own_text(paragraph) -> str:
    out = []
    for run in paragraph.findall(HP + "run"):
        for t in run.findall(HP + "t"):
            out.append(t.text or "")
            out.extend(" " + (child.tail or "") for child in t)
    return "".join(out)


def _number(text: str):
    match = _NUMBER.match(text.strip())
    if not match:
        return None
    value = float(match.group(1).replace(",", ""))
    return -value if text.strip()[0] in _NEGATIVE else value


def image_size(data: bytes):
    """(width, height) in pixels for PNG, JPEG, GIF and BMP; None if unknown."""
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
        return struct.unpack(">II", data[16:24])
    if data[:6] in (b"GIF87a", b"GIF89a") and len(data) >= 10:
        return struct.unpack("<HH", data[6:10])
    if data[:2] == b"BM" and len(data) >= 26:
        width, height = struct.unpack("<ii", data[18:26])
        return width, abs(height)
    if data[:2] == b"\xff\xd8":
        position = 2
        while position + 9 < len(data):
            if data[position] != 0xFF:
                position += 1
                continue
            marker = data[position + 1]
            if marker in (0xC0, 0xC1, 0xC2):
                height, width = struct.unpack(">HH", data[position + 5 : position + 9])
                return width, height
            if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                position += 2
                continue
            position += 2 + struct.unpack(">H", data[position + 2 : position + 4])[0]
    return None


def has_gps(data: bytes) -> bool:
    """True when a JPEG carries an EXIF GPS block with at least one entry."""
    position = 2 if data[:2] == b"\xff\xd8" else len(data)
    while position + 4 <= len(data) and data[position] == 0xFF:
        marker = data[position + 1]
        length = int.from_bytes(data[position + 2 : position + 4], "big")
        if marker == 0xE1 and data[position + 4 : position + 10] == b"Exif\0\0":
            tiff = data[position + 10 : position + 2 + length]
            order = {b"II": "little", b"MM": "big"}.get(tiff[:2])
            if order is None:
                return False

            def number(at: int, size: int) -> int:
                return int.from_bytes(tiff[at : at + size], order)

            first = number(4, 4)
            for index in range(number(first, 2)):
                entry = first + 2 + 12 * index
                if number(entry, 2) == 0x8825:  # pointer to the GPS block
                    block = number(entry + 8, 4)
                    return 0 < block < len(tiff) and number(block, 2) > 0
            return False
        if marker == 0xDA:  # image data starts; no metadata after this
            break
        position += 2 + length
    return False


def translucent(data: bytes):
    """True when a PNG has partly transparent pixels, False when it has none,
    None when the pixels cannot be read here (Pillow is not installed)."""
    if data[:8] != b"\x89PNG\r\n\x1a\n" or len(data) < 26:
        return False
    if data[25] not in (4, 6) and b"tRNS" not in data[: max(data.find(b"IDAT"), 0)]:
        return False  # no alpha channel and no transparency table
    try:
        from PIL import Image
    except ImportError:
        return None
    histogram = Image.open(io.BytesIO(data)).convert("RGBA").getchannel("A").histogram()
    return any(histogram[1:255])


class _Styles:
    def __init__(self, header):
        self.char = {c.get("id"): c for c in header.iter(HH + "charPr")}
        self.fill = {}
        for border in header.iter(HH + "borderFill"):
            brush = border.find(".//" + HC + "winBrush")
            self.fill[border.get("id")] = _rgb(
                brush.get("faceColor") if brush is not None else None
            )
        self.fonts = {}
        for face in header.iter(HH + "fontface"):
            if face.get("lang", "").upper() == "HANGUL":
                self.fonts = {f.get("id"): f.get("face") for f in face.findall(HH + "font")}

    def text_color(self, char_id):
        item = self.char.get(char_id)
        return _rgb(item.get("textColor")) if item is not None else None

    def shade(self, char_id):
        """Background drawn behind the glyphs themselves (a badge or highlight)."""
        item = self.char.get(char_id)
        return _rgb(item.get("shadeColor")) if item is not None else None

    def height(self, char_id) -> int:
        item = self.char.get(char_id)
        return int(item.get("height", "1000")) if item is not None else 1000

    def family(self, char_id):
        item = self.char.get(char_id)
        ref = item.find(HH + "fontRef") if item is not None else None
        return self.fonts.get(ref.get("hangul")) if ref is not None else None


def _column_edges(table):
    """Per row: {column index: x} for rows whose cells start at column 0 and
    leave no hole. Rows covered from above by a row span are skipped."""
    edges = []
    for row in table.findall(HP + "tr"):
        cells = []
        for tc in row.findall(HP + "tc"):
            address, span, size = (
                tc.find(HP + "cellAddr"),
                tc.find(HP + "cellSpan"),
                tc.find(HP + "cellSz"),
            )
            if address is None or size is None:
                cells = []
                break
            cells.append(
                (
                    int(address.get("colAddr", "0")),
                    int(span.get("colSpan", "1")) if span is not None else 1,
                    int(size.get("width", "0")),
                )
            )
        cells.sort()
        position, x, found = 0, 0, {0: 0}
        for column, span, width in cells:
            if column != position:
                found = None
                break
            position, x = column + span, x + width
            found[position] = x
        if found and len(found) > 1:
            edges.append(found)
    return edges


def _check_table(table, number, section, styles, sizes, out) -> None:
    where = {"section": section, "table": number}
    rows = table.findall(HP + "tr")
    declared = table.get("rowCnt")
    if declared is not None and declared.isdigit() and int(declared) != len(rows):
        out["block"].append(
            dict(
                where,
                type="table_row_count",
                message=f"table declares rowCnt={declared} but holds {len(rows)} rows",
            )
        )
    for index, row in enumerate(rows):
        if not row.findall(HP + "tc"):
            out["block"].append(
                dict(
                    where,
                    type="table_row_without_cell",
                    row=index,
                    message="a table row starts no cell; merge the row away or add a cell",
                )
            )
    # A vertical rule is broken when two rows each have a line the other row
    # does not have, and the two lines sit almost on top of each other. A
    # narrow column that every row shares is not a broken rule.
    row_lines = [set(found.values()) for found in _column_edges(table)]
    gap = next(
        (
            abs(a - b)
            for i, first in enumerate(row_lines)
            for second in row_lines[i + 1 :]
            for a in first - second
            for b in second - first
            if SEAM_MIN_MM * MM <= abs(a - b) <= SEAM_MAX_MM * MM
        ),
        None,
    )
    if gap is not None:
        out["fix"].append(
            dict(
                where,
                type="column_seam_misaligned",
                message=f"two rows draw a column line {gap / MM:.1f}mm apart; "
                "align the cell widths so the vertical rule is straight",
            )
        )
    fills = set()
    for tc in table.findall(HP + "tr/" + HP + "tc"):
        size, margin, address = (
            tc.find(HP + "cellSz"),
            tc.find(HP + "cellMargin"),
            tc.find(HP + "cellAddr"),
        )
        if size is None:
            continue
        cell = dict(
            where,
            row=address.get("rowAddr") if address is not None else "?",
            col=address.get("colAddr") if address is not None else "?",
        )
        width = int(size.get("width", "0"))
        side = (
            int(margin.get("left", "0")) + int(margin.get("right", "0"))
            if margin is not None and tc.get("hasMargin") == "1"
            else 0
        )
        paragraphs = tc.findall(HP + "subList/" + HP + "p")
        text = "".join(_own_text(p) for p in paragraphs).strip()
        if tc.find(".//" + HP + "tbl") is not None:
            out["review"].append(
                dict(cell, type="nested_table", message="a table sits inside a cell")
            )
        if width > 0 and side > width - MM:
            out["fix"].append(
                dict(
                    cell,
                    type="cell_margin_exceeds_width",
                    message="left and right cell margins leave no room; Hancom "
                    "widens the cell and the table crosses its right edge",
                )
            )
        elif len(text) >= 2 and 0 < width < NARROW_CELL_MM * MM:
            out["fix"].append(
                dict(
                    cell,
                    type="narrow_text_cell",
                    message=f"text sits in a {width / MM:.1f}mm cell; it stacks one "
                    "character per line",
                )
            )
        for picture in tc.findall(HP + "subList/" + HP + "p/" + HP + "run/" + HP + "pic"):
            picture_size = picture.find(HP + "sz")
            if picture_size is not None and int(picture_size.get("width", "0")) > width - side:
                out["fix"].append(
                    dict(
                        cell,
                        type="picture_wider_than_cell",
                        message="a picture is wider than the cell that holds it",
                    )
                )
        background = styles.fill.get(tc.get("borderFillIDRef"))
        if background is not None:
            fills.add(background)
        _check_runs(paragraphs, background or (255, 255, 255), cell, styles, out)
    for first in sorted(fills):
        for second in sorted(fills):
            if first < second:
                distance = sum((a - b) ** 2 for a, b in zip(first, second)) ** 0.5
                if distance > 45 and abs(_gray(first) - _gray(second)) < 10:
                    out["review"].append(
                        dict(
                            where,
                            type="fills_merge_in_grayscale",
                            message="two cell colours look the same on a black and "
                            "white print; change the lightness of one",
                        )
                    )
                    return


def _check_runs(paragraphs, surface, where, styles, out) -> None:
    for paragraph in paragraphs:
        for run in paragraph.findall(HP + "run"):
            drawn = "".join(
                (t.text or "") + "".join(child.tail or "" for child in t)
                for t in run.findall(HP + "t")
            )
            if not drawn.strip():
                continue
            char_id = run.get("charPrIDRef")
            background = styles.shade(char_id) or surface
            out["families"].add(styles.family(char_id))
            color = styles.text_color(char_id) or (0, 0, 0)
            out["colors"].update((color, background))
            ratio = contrast(color, background)
            if ratio < CONTRAST_REVIEW:
                level = "fix" if ratio < CONTRAST_FIX else "review"
                key = (level, color, background)
                if key not in out["seen"]:
                    out["seen"].add(key)
                    out[level].append(
                        dict(
                            where,
                            type="low_contrast",
                            ratio=round(ratio, 2),
                            message=f"text #{'%02X%02X%02X' % color} on "
                            f"#{'%02X%02X%02X' % background} has contrast {ratio:.1f}",
                        )
                    )
            if styles.height(char_id) < SMALL_TEXT_PT * 100:
                key = ("small", char_id)
                if key not in out["seen"]:
                    out["seen"].add(key)
                    out["review"].append(
                        dict(
                            where,
                            type="small_text",
                            message=f"text is {styles.height(char_id) / 100:g}pt; "
                            f"below {SMALL_TEXT_PT}pt is hard to read in print",
                        )
                    )


def _check_sums(table, where, out) -> None:
    rows = [
        ["".join(_own_text(p) for p in tc.findall(HP + "subList/" + HP + "p")).strip()
         for tc in row.findall(HP + "tc")]
        for row in table.findall(HP + "tr")
    ]  # fmt: skip
    if len(rows) < 3 or len({len(r) for r in rows}) != 1:
        return
    if any("소계" in row[0] for row in rows):
        return
    total_index = next(
        (i for i in range(len(rows) - 1, 0, -1) if _TOTAL_LABEL.match(rows[i][0])), None
    )
    if total_index is None or total_index < 2:
        return
    for column in range(1, len(rows[0])):
        total = _number(rows[total_index][column])
        parts = [_number(rows[i][column]) for i in range(1, total_index)]
        if total is None or any(p is None for p in parts):
            continue
        cells = [rows[i][column] for i in range(1, total_index + 1)]
        rate = _NOT_ADDITIVE.search(rows[0][column]) or any("%" in c for c in cells)
        if rate and abs(total - 100) > 0.6:
            continue  # a rate, an average or a score: the last row is not a sum
        if abs(sum(parts) - total) > 0.51:
            out["review"].append(
                dict(
                    where,
                    type="table_sum_mismatch",
                    col=column,
                    message=f"column '{rows[0][column]}': rows add up to "
                    f"{sum(parts):,.10g} but the total row says {total:,.10g}",
                )
            )


def _check_headcounts(text: str, where, out) -> None:
    """'N명(P%)' pairs in one block must agree on one total."""
    low, high = 0.0, float("inf")
    pairs = _HEADCOUNT.findall(text)
    if len(pairs) < 2:
        return
    for count, percent in pairs:
        count, half = float(count.replace(",", "")), (0.05 if "." in percent else 0.5)
        percent = float(percent)
        if percent <= half:
            return
        low = max(low, count / (percent + half) * 100)
        high = min(high, count / (percent - half) * 100)
    if low > high:
        out["review"].append(
            dict(
                where,
                type="headcount_ratio_mismatch",
                message="the people counts and their percentages do not share one total",
            )
        )


def _check_marker_order(paragraphs, section, out) -> None:
    last: dict[str, int] = {}
    depth = None  # level of the previous item marker; None before the first one
    kinds = [kind for kind, _pattern in _MARKERS]
    for paragraph in paragraphs:
        text = _own_text(paragraph).strip()
        if re.match(r"붙\s*임", text):
            last = {"1.": 1} if re.search(r"\b1\.\s", text) else {}
            depth = None
            continue  # an attachment list starts its own numbering
        for level, (kind, pattern) in enumerate(_MARKERS):
            match = pattern.match(text)
            if not match:
                continue
            token = match.group(1)
            if token.isdigit():
                ordinal = int(token)
            elif token in _KOREAN_ORDER:
                ordinal = _KOREAN_ORDER.index(token) + 1
            else:
                ordinal = ord(token) - ord("①") + 1
            previous = last.get(kind)
            if ordinal != 1 and previous is not None and ordinal != previous + 1:
                out["review"].append(
                    dict(
                        section=section,
                        type="marker_order",
                        message=f"item marker jumps from position {previous} to "
                        f"{ordinal} in the '{kind}' series: {text[:24]}",
                    )
                )
            if depth is not None and level > depth + 1 and ("skip", depth, level) not in out["seen"]:
                out["seen"].add(("skip", depth, level))
                out["review"].append(
                    dict(
                        section=section,
                        type="marker_level_skip",
                        message=f"item marker goes from '{kinds[depth]}' straight to "
                        f"'{kind}' and skips '{kinds[depth + 1]}': {text[:24]}",
                    )
                )
            last[kind] = ordinal
            depth = level
            break


def inspect_typesetting(header, sections, items: dict, read) -> dict:
    """header: header.xml root. sections: [(name, root)]. items: manifest id ->
    href. read(href) -> bytes or None."""
    styles = _Styles(header)
    out = {
        "block": [], "fix": [], "review": [],
        "families": set(), "colors": set(), "seen": set(),
    }  # fmt: skip
    sizes: dict[str, tuple | None] = {}
    for section, root in sections:
        body = [p for p in root.findall(HP + "p")]
        _check_runs(body, (255, 255, 255), {"section": section}, styles, out)
        _check_marker_order(body, section, out)
        for paragraph in body:
            _check_headcounts(_own_text(paragraph), {"section": section}, out)
        for number, table in enumerate(root.iter(HP + "tbl"), 1):
            where = {"section": section, "table": number}
            _check_table(table, number, section, styles, sizes, out)
            _check_sums(table, where, out)
            _check_headcounts(
                " ".join(
                    _own_text(p) for p in table.iter(HP + "p")
                ),
                where,
                out,
            )
        for picture in root.iter(HP + "pic"):
            image = picture.find(".//" + HC + "img")
            size = picture.find(HP + "sz")
            if image is None or size is None:
                continue
            reference = image.get("binaryItemIDRef")
            if reference not in sizes:
                data = read(items.get(reference, ""))
                sizes[reference] = image_size(data) if data else None
            pixels = sizes[reference]
            width, height = int(size.get("width", "0")), int(size.get("height", "0"))
            if not pixels or not width or not height or not pixels[0] or not pixels[1]:
                continue
            where = {"section": section, "image": reference}
            dpi = pixels[0] / (width / 7200)
            if dpi < DPI_REVIEW:
                out["fix" if dpi < DPI_FIX else "review"].append(
                    dict(
                        where,
                        type="low_resolution_image",
                        dpi=round(dpi),
                        message=f"image prints at {dpi:.0f}dpi; use a larger source "
                        "or place it smaller",
                    )
                )
            clip = picture.find(HP + "imgClip")
            cropped = clip is not None and (
                int(clip.get("left", "0")) or int(clip.get("top", "0"))
            )
            stretch = abs((width / height) / (pixels[0] / pixels[1]) - 1)
            if not cropped and stretch > STRETCH_LIMIT:
                out["fix"].append(
                    dict(
                        where,
                        type="stretched_image",
                        message=f"image is stretched {stretch:.0%} from its own "
                        "proportion",
                    )
                )
    # A picture used as a cell background: Hancom can draw partly transparent
    # pixels as a dark edge (measured by hangeul-gosu; not confirmed here).
    for fill in header.iter(HH + "borderFill"):
        image = fill.find(".//" + HC + "imgBrush/" + HC + "img")
        data = read(items.get(image.get("binaryItemIDRef"), "")) if image is not None else None
        state = translucent(data) if data else False
        if state is not False:
            out["fix" if state else "review"].append(
                dict(
                    type="cell_image_translucent" if state else "cell_image_alpha_unchecked",
                    border_fill=fill.get("id"),
                    message="a cell background image has partly transparent pixels; "
                    "flatten it on the cell colour"
                    if state
                    else "a cell background image has an alpha channel; its pixels "
                    "were not read (Pillow is not installed)",
                )
            )
    # A photo that still says where it was taken.
    for item, href in sorted(items.items()):
        if href.lower().endswith((".jpg", ".jpeg")) and has_gps(read(href) or b""):
            out["review"].append(
                dict(
                    type="photo_has_gps",
                    item=item,
                    message=f"photo {href} carries the place it was taken (EXIF GPS); "
                    "remove it before the file leaves the organisation",
                )
            )
    families = sorted(f for f in out["families"] if f)
    if len(families) > MAX_FONT_FAMILIES:
        out["review"].append(
            dict(
                type="many_font_families",
                families=families,
                message=f"{len(families)} font families are in use; keep to "
                f"{MAX_FONT_FAMILIES} or fewer",
            )
        )
    hues = set()
    for color in out["colors"]:
        hue, saturation, value = colorsys.rgb_to_hsv(*(c / 255 for c in color))
        if saturation > 0.25 and value > 0.2:
            hues.add(int(hue * 12 + 0.5) % 12)
    if len(hues) > MAX_HUES:
        out["review"].append(
            dict(
                type="many_hues",
                message=f"{len(hues)} colour families are in use; keep to "
                f"{MAX_HUES} or fewer",
            )
        )
    return {
        "ok": not out["block"],
        "block": out["block"],
        "fix": out["fix"],
        "review": out["review"],
    }
