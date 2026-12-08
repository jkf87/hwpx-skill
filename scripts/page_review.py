"""Read page facts from rhwp page SVGs: fill, bottom gap, tail lines.

Measurement only. A renderer is not Hancom: line height and glyph width differ
by a few millimetres, so findings here are advisory and leave a safety margin.

Known limit of the vendored rhwp 0.7.10: a generated paragraph of five lines or
more is followed by a page break, and it does not apply the Korean line-break
unit. A "page_underfull" finding right after a long paragraph is therefore a
renderer effect until Hancom confirms it.

The SVG text reader, the content-bottom rule and the tail-line rule are adapted
from yoorrard/hangeul-gosu (MIT): tools/svgtext.py, tools/pagetext.py and
tools/tails.py. See THIRD_PARTY_NOTICES.md.
"""

from __future__ import annotations

import html
import re
import zipfile
from pathlib import Path

PX_PER_MM = 96 / 25.4
HWPUNIT_PER_MM = 7200 / 25.4
TEXT = re.compile(
    r'<text (?:x="([0-9.\-]+)" y="([0-9.\-]+)"'
    r'|transform="translate\(([0-9.\-]+),\s*([0-9.\-]+)\)[^"]*")'
    r'[^>]*?font-size="([0-9.]+)"[^>]*>([^<]*)</text>'
)
# Bottom slack kept because Hancom pages can run a few millimetres longer.
OVERFULL_SLACK_MM = 3.0
# A page that is not the last one and leaves this much empty is worth a look.
UNDERFULL_RATIO = 0.75
TAIL_MAX_CHARS = 3


def body_area(hwpx: Path) -> dict:
    """Body box of the first section in millimetres (top, bottom, left, right)."""
    with zipfile.ZipFile(hwpx) as archive:
        section = archive.read("Contents/section0.xml").decode("utf-8")
    page = re.search(r'<hp:pagePr[^>]*width="(\d+)"[^>]*height="(\d+)"', section)
    margin = re.search(r"<hp:margin[^>]*/>", section)
    if not page or not margin:
        raise ValueError("section0.xml has no page definition")

    def value(name: str) -> int:
        found = re.search(name + r'="(\d+)"', margin.group(0))
        return int(found.group(1)) if found else 0

    width, height = int(page.group(1)), int(page.group(2))
    return {
        "top": (value("top") + value("header")) / HWPUNIT_PER_MM,
        "bottom": (height - value("bottom") - value("footer")) / HWPUNIT_PER_MM,
        "left": value("left") / HWPUNIT_PER_MM,
        "right": (width - value("right")) / HWPUNIT_PER_MM,
    }


def glyphs(svg: str) -> list[tuple[float, float, float, str]]:
    """(x, y, font size, character) for every drawn glyph, in drawing order."""
    body = svg[max(svg.find("</defs>"), 0):]
    found = []
    for match in TEXT.finditer(body):
        x = match.group(1) if match.group(1) is not None else match.group(3)
        y = match.group(2) if match.group(2) is not None else match.group(4)
        found.append(
            (float(x), float(y), float(match.group(5)), html.unescape(match.group(6)))
        )
    return found


def lines(svg: str) -> list[dict]:
    """Group glyphs into visual lines: same baseline, x continues rightward."""
    grouped: list[dict] = []
    for x, y, size, character in glyphs(svg):
        last = grouped[-1] if grouped else None
        if (
            last
            and abs(last["y"] - y) < 0.6
            and x >= last["x1"] - 1
            and x - last["x1"] < 4.5 * size
        ):
            last["text"] += character
            last["x1"] = x
            last["size"] = max(last["size"], size)
        else:
            grouped.append({"x0": x, "x1": x, "y": y, "size": size, "text": character})
    return grouped


def content_bottom(svg: str, top_px: float, bottom_px: float) -> float:
    """Lowest drawn thing inside the body box, in px from the page top.

    Table rules and fills count too: a cell with space under its text ends at
    its border, not at its last glyph.
    """
    body = svg[max(svg.find("</defs>"), 0):]
    lowest = 0.0
    for _x, y, _size, _character in glyphs(svg):
        if top_px - 1 <= y < bottom_px:
            lowest = max(lowest, y + 2)
    ends = []
    for match in re.finditer(
        r'<(?:rect|image)[^>]* y="([0-9.]+)"[^>]* height="([0-9.]+)"', body
    ):
        if top_px <= float(match.group(1)):
            ends.append(float(match.group(1)) + float(match.group(2)))
    for match in re.finditer(
        r'<line[^>]* x1="[0-9.]+" y1="([0-9.]+)" x2="[0-9.]+" y2="([0-9.]+)"', body
    ):
        y1, y2 = float(match.group(1)), float(match.group(2))
        if top_px <= min(y1, y2):
            ends.append(max(y1, y2))
    for end in ends:
        if end <= bottom_px + 1:
            lowest = max(lowest, end)
    return lowest


def tail_lines(svg: str, top_px: float, bottom_px: float) -> list[dict]:
    """Lines where only one to three characters wrapped onto a new line."""
    found = []
    grouped = [line for line in lines(svg) if top_px - 1 <= line["y"] <= bottom_px + 2]
    for previous, current in zip(grouped, grouped[1:]):
        tail = re.sub(r"\s", "", current["text"])
        lead = re.sub(r"\s", "", previous["text"])
        core = re.sub(r"[^0-9A-Za-z가-힣]", "", tail)
        if not (len(core) <= TAIL_MAX_CHARS and 1 <= len(tail) <= TAIL_MAX_CHARS + 2):
            continue
        if len(lead) < 7:
            continue
        gap = current["y"] - previous["y"]
        if not 0 < gap <= 2.1 * max(current["size"], previous["size"]):
            continue
        centered = (
            abs(
                (previous["x0"] + previous["x1"]) / 2
                - (current["x0"] + current["x1"]) / 2
            )
            < 6
        )
        if not (centered or -3 <= current["x0"] - previous["x0"] <= 24):
            continue
        if previous["x1"] - previous["x0"] < 12 * previous["size"] * 0.5:
            continue
        if abs(previous["size"] - current["size"]) > 0.6:
            continue  # a different size is a different paragraph
        found.append({"before": lead[-12:], "tail": tail})
    return found


def review_pages(hwpx: Path, svgs: list[Path]) -> dict:
    """Per-page facts plus advisory findings. Never a visual approval."""
    area = body_area(hwpx)
    top_px, bottom_px = area["top"] * PX_PER_MM, area["bottom"] * PX_PER_MM
    body_height = area["bottom"] - area["top"]
    pages, findings = [], []
    for number, svg_path in enumerate(svgs, 1):
        svg = svg_path.read_text(encoding="utf-8")
        used = max(content_bottom(svg, top_px, bottom_px) - top_px, 0) / PX_PER_MM
        tails = tail_lines(svg, top_px, bottom_px)
        page = {
            "page": number,
            "fill": round(used / body_height, 3) if body_height else None,
            "bottom_gap_mm": round(body_height - used, 1),
            "tail_lines": tails,
        }
        pages.append(page)
        last = number == len(svgs)
        if not last and used and used < body_height * UNDERFULL_RATIO:
            findings.append(
                {
                    "page": number,
                    "code": "page_underfull",
                    "message": f"page {number} is {page['fill']:.0%} full before a "
                    "page break; move the break or the next block",
                }
            )
        if body_height - used < OVERFULL_SLACK_MM and not last:
            findings.append(
                {
                    "page": number,
                    "code": "page_tight",
                    "message": f"page {number} leaves {page['bottom_gap_mm']}mm; "
                    "Hancom may push the last line to the next page",
                }
            )
        for tail in tails:
            findings.append(
                {
                    "page": number,
                    "code": "tail_line",
                    "message": f"page {number}: only '{tail['tail']}' wrapped "
                    f"after '...{tail['before']}'",
                }
            )
    if len(pages) > 1 and pages[-1]["fill"] is not None and pages[-1]["fill"] < 0.08:
        findings.append(
            {
                "page": len(pages),
                "code": "last_page_nearly_empty",
                "message": f"last page holds {pages[-1]['fill']:.0%} of a page; "
                "shorten the content or tighten an earlier page",
            }
        )
    return {
        "engine": "rhwp",
        "body_height_mm": round(body_height, 1),
        "pages": pages,
        "findings": findings,
    }
