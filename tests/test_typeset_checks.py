#!/usr/bin/env python3
"""typeset_checks.py 회귀 시험 — 생성기와 무관한 조판 점검.

보는 것: 심어 둔 결함을 등급에 맞게 잡는가, 깨끗한 문서에서 막음·고칠 것이
0인가, 품질 게이트가 등급대로 상태를 정하는가.
사용법: python3 tests/test_typeset_checks.py
"""
import re
import struct
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from package_inspection import inspect_package  # noqa: E402
from quality_gate import run_quality_gate  # noqa: E402
import typeset_checks  # noqa: E402

PASS, FAIL = 0, 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ✓ {name}")
    else:
        FAIL += 1
        print(f"  ✗ {name} {detail}")


MD = """# 예산 계획

1. 첫째 항목
3. 셋째 항목

참여 인원은 교원 30명(60%)이고 학부모 30명(30%)이다.

| 비목 | 금액(천 원) |
| --- | --- |
| 강사 수당 | 12,000 |
| 교재 제작 | 6,000 |
| 합계 | 19,000 |
"""

CLEAN = """# 예산 계획

1. 첫째 항목
2. 둘째 항목

참여 인원은 교원 30명(60%)이고 학부모 20명(40%)이다.

| 비목 | 금액(천 원) |
| --- | --- |
| 강사 수당 | 12,000 |
| 교재 제작 | 6,000 |
| 합계 | 18,000 |
"""


def build(tmp, name, text):
    source = tmp / (name + ".md")
    source.write_text(text, encoding="utf-8")
    out = tmp / (name + ".hwpx")
    run = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "md2hwpx.py"), str(source), "-o", str(out)],
        capture_output=True, text=True,
    )
    assert run.returncode == 0, run.stderr
    return out


def rewrite(source, target, edit_section=None, edit_header=None):
    with zipfile.ZipFile(source) as zin, zipfile.ZipFile(target, "w") as zout:
        for info in zin.infolist():
            data = zin.read(info.filename)
            if info.filename == "Contents/section0.xml" and edit_section:
                data = edit_section(data.decode("utf-8")).encode("utf-8")
            if info.filename == "Contents/header.xml" and edit_header:
                data = edit_header(data.decode("utf-8")).encode("utf-8")
            zout.writestr(info, data)
    return target


def types(path, level):
    return [f["type"] for f in inspect_package(path)["typesetting"][level]]


print("[1] 작은 함수")
check("검정/흰색 대비 21", round(typeset_checks.contrast((0, 0, 0), (255, 255, 255))) == 21)
check("연회색/흰색 대비 3 미만", typeset_checks.contrast((200, 200, 200), (255, 255, 255)) < 3)
png = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR" + struct.pack(">II", 640, 480)
check("PNG 크기 읽기", typeset_checks.image_size(png) == (640, 480))
check("모르는 형식은 None", typeset_checks.image_size(b"not an image") is None)

with tempfile.TemporaryDirectory() as td:
    tmp = Path(td)
    clean = build(tmp, "clean", CLEAN)
    planted = build(tmp, "planted", MD)

    print("[2] 깨끗한 문서")
    result = inspect_package(clean)["typesetting"]
    check("막음 0", result["block"] == [], str(result["block"]))
    check("고칠 것 0", result["fix"] == [], str(result["fix"]))
    check("살펴볼 것 0", result["review"] == [], str(result["review"]))

    print("[3] 살펴볼 것(상태를 바꾸지 않음)")
    review = types(planted, "review")
    check("합계 불일치", "table_sum_mismatch" in review, str(review))
    check("인원·비율 불일치", "headcount_ratio_mismatch" in review, str(review))
    check("항목 기호 건너뜀", "marker_order" in review, str(review))
    gate = run_quality_gate(planted, hancom="off")
    check("게이트 상태는 그대로 통과", gate["status"] in {"PASS", "WARN"} and gate["ok"], gate["status"])
    check("게이트에 기록됨", len(gate["checks"]["typesetting"]["review"]) >= 3)
    check("경고 문구에는 안 들어감", not any("table_sum_mismatch" in w for w in gate["warnings"]))

    print("[4] 고칠 것(경고)")
    def squeeze(x):  # second column of the first body row: 1mm wide
        cells = list(re.finditer(r'<hp:cellSz width="(\d+)"', x))
        m = cells[3]
        return x[: m.start(1)] + "283" + x[m.end(1):]
    narrow = rewrite(clean, tmp / "narrow.hwpx", squeeze)
    fix = types(narrow, "fix")
    check("좁은 칸의 글 또는 여백 초과", {"narrow_text_cell", "cell_margin_exceeds_width"} & set(fix), str(fix))
    def kink(x):  # same cell 2mm narrower: its right edge no longer meets the others
        cells = list(re.finditer(r'<hp:cellSz width="(\d+)"', x))
        m = cells[2]
        return x[: m.start(1)] + str(int(m.group(1)) - 567) + x[m.end(1):]
    kinked = rewrite(clean, tmp / "kink.hwpx", kink)
    check("어긋난 세로선", "column_seam_misaligned" in types(kinked, "fix"), str(types(kinked, "fix")))
    def pale(h):  # body text colour -> light grey
        return re.sub(r'(<hh:charPr id="0"[^>]*textColor=")#[0-9A-Fa-f]{6}', r"\g<1>#D0D0D0", h, count=1)
    faint = rewrite(clean, tmp / "faint.hwpx", edit_header=pale)
    check("낮은 대비", "low_contrast" in types(faint, "fix"), str(types(faint, "fix")))
    gate = run_quality_gate(faint, hancom="off")
    check("게이트 WARN", gate["status"] == "WARN" and any("low_contrast" in w for w in gate["warnings"]), gate["status"])

    print("[5] 막음(오류)")
    def wrong_rows(x):
        return re.sub(r'rowCnt="(\d+)"', lambda m: f'rowCnt="{int(m.group(1)) + 1}"', x, count=1)
    broken = rewrite(clean, tmp / "broken.hwpx", wrong_rows)
    check("rowCnt 불일치", "table_row_count" in types(broken, "block"))
    gate = run_quality_gate(broken, hancom="off")
    check("게이트 FAIL", gate["status"] == "FAIL" and not gate["ok"])

print("[6] 오탐·미탐 회귀 (검증자 지적 FIX_1)")
from lxml import etree  # noqa: E402

NSMAP = 'xmlns:hp="%s" xmlns:hh="%s" xmlns:hc="%s"' % (
    typeset_checks.NS["hp"], typeset_checks.NS["hh"], typeset_checks.NS["hc"])


def new_out():
    return {"block": [], "fix": [], "review": [], "families": set(), "colors": set(), "seen": set()}


def mini_table(rows):
    """rows: list of rows, each a list of (width, text)."""
    xml = f'<hp:tbl {NSMAP} rowCnt="{len(rows)}">'
    for r, row in enumerate(rows):
        xml += "<hp:tr>"
        for c, (width, text) in enumerate(row):
            xml += (f'<hp:tc borderFillIDRef="1" hasMargin="0"><hp:subList><hp:p paraPrIDRef="0">'
                    f'<hp:run charPrIDRef="0"><hp:t>{text}</hp:t></hp:run></hp:p></hp:subList>'
                    f'<hp:cellAddr colAddr="{c}" rowAddr="{r}"/><hp:cellSpan colSpan="1" rowSpan="1"/>'
                    f'<hp:cellSz width="{width}" height="1000"/></hp:tc>')
        xml += "</hp:tr>"
    return etree.fromstring(xml + "</hp:tbl>")


def mini_styles(char_attrs='height="1000" textColor="#000000" shadeColor="none"'):
    return typeset_checks._Styles(etree.fromstring(
        f'<hh:head {NSMAP}><hh:charPr id="0" {char_attrs}/></hh:head>'))


def table_types(rows, level="fix"):
    out = new_out()
    typeset_checks._check_table(mini_table(rows), 1, "s", mini_styles(), {}, out)
    return [f["type"] for f in out[level]]


MM3 = round(3 * typeset_checks.MM)
aligned = [[(20000, "가"), (MM3, "v"), (15000, "나")]] * 3
check("정렬된 3mm 열은 세로선 어긋남이 아님", "column_seam_misaligned" not in table_types(aligned))
kinked_rows = [[(20000, "가"), (15000, "나")], [(20000 + round(2 * typeset_checks.MM), "가"), (15000, "나")]]
check("행끼리 2mm 어긋난 세로선은 잡음", "column_seam_misaligned" in table_types(kinked_rows))


def run_types(paragraph_xml, styles, level):
    out = new_out()
    paragraph = etree.fromstring(f"<hp:p {NSMAP}>{paragraph_xml}</hp:p>")
    typeset_checks._check_runs([paragraph], (255, 255, 255), {}, styles, out)
    return [f["type"] for f in out[level]]


badge = mini_styles('height="1000" textColor="#FFFFFF" shadeColor="#17396B"')
plain = '<hp:run charPrIDRef="0"><hp:t>배지</hp:t></hp:run>'
check("어두운 글자 바탕 위 흰 글자는 낮은 대비가 아님", "low_contrast" not in run_types(plain, badge, "fix"))
white = mini_styles('height="1000" textColor="#FFFFFF" shadeColor="none"')
check("바탕 없는 흰 글자는 낮은 대비", "low_contrast" in run_types(plain, white, "fix"))
small = mini_styles('height="600" textColor="#000000" shadeColor="none"')
after_control = '<hp:run charPrIDRef="0"><hp:t><hp:nbSpace/>글</hp:t></hp:run>'
check("인라인 컨트롤 뒤 글만 있는 run도 점검", "small_text" in run_types(after_control, small, "review"))

check("▲는 증가(양수)", typeset_checks._number("▲10") == 10)
check("▼·▽·△는 음수", [typeset_checks._number(x) for x in ("▼10", "▽10", "△1,200", "-3")] == [-10, -10, -1200, -3])


def sum_types(rows):
    out = new_out()
    typeset_checks._check_sums(mini_table([[(10000, c) for c in row] for row in rows]), {}, out)
    return [f["type"] for f in out["review"]]


check("비율 열(합계가 100이 아님)은 합산하지 않음",
      sum_types([["사업", "집행률(%)"], ["가", "80%"], ["나", "90%"], ["합계", "85%"]]) == [])
check("평균·점수 열은 합산하지 않음",
      sum_types([["과정", "평균 점수"], ["가", "4.5"], ["나", "4.7"], ["계", "4.6"]]) == [])
check("구성비 열(합계 100)은 합산함",
      sum_types([["구분", "구성비"], ["가", "60%"], ["나", "30%"], ["합계", "100%"]]) == ["table_sum_mismatch"])
check("맞는 구성비는 통과",
      sum_types([["구분", "구성비"], ["가", "60%"], ["나", "40%"], ["합계", "100%"]]) == [])
check("금액 열은 그대로 합산",
      sum_types([["비목", "금액"], ["가", "12,000"], ["나", "6,000"], ["합계", "19,000"]]) == ["table_sum_mismatch"])


def marker_types(lines):
    out = new_out()
    paragraphs = [etree.fromstring(f'<hp:p {NSMAP}><hp:run charPrIDRef="0"><hp:t>{t}</hp:t></hp:run></hp:p>')
                  for t in lines]
    typeset_checks._check_marker_order(paragraphs, "s", out)
    return [f["type"] for f in out["review"]]


check("계층 건너뜀(1. 다음 1))을 잡음", "marker_level_skip" in marker_types(["1. 첫째", "1) 하위"]))
check("차례대로 내려가면 통과", marker_types(["1. 첫째", "가. 둘째", "1) 셋째", "2. 다시 위로", "가. 아래"]) == [])
check("같은 층 번호 건너뜀은 그대로 잡음", "marker_order" in marker_types(["1. 첫째", "3. 셋째"]))

import struct  # noqa: E402


def jpeg_with_exif(gps_entries):
    """Smallest JPEG head with an EXIF block: IFD0 points at a GPS block."""
    gps = struct.pack("<H", gps_entries) + b"\x01\x00\x02\x00\x02\x00\x00\x00N\x00\x00\x00" * gps_entries + b"\0" * 4
    ifd0 = struct.pack("<HHHII", 1, 0x8825, 4, 1, 26) + b"\0" * 4
    tiff = b"II*\x00" + struct.pack("<I", 8) + ifd0 + gps
    body = b"Exif\0\0" + tiff
    return b"\xff\xd8\xff\xe1" + struct.pack(">H", len(body) + 2) + body + b"\xff\xda"


check("GPS가 든 사진을 찾음", typeset_checks.has_gps(jpeg_with_exif(1)) is True)
check("GPS 블록이 비면 통과", typeset_checks.has_gps(jpeg_with_exif(0)) is False)
check("EXIF 없는 JPEG·다른 형식은 통과",
      typeset_checks.has_gps(b"\xff\xd8\xff\xda") is False and typeset_checks.has_gps(b"\x89PNG") is False)

try:
    from PIL import Image
    import io as _io

    def png(mode, color):
        buffer = _io.BytesIO()
        Image.new(mode, (4, 4), color).save(buffer, "PNG")
        return buffer.getvalue()

    check("반투명 화소가 있는 PNG", typeset_checks.translucent(png("RGBA", (10, 20, 30, 128))) is True)
    check("알파 채널이 있어도 불투명하면 통과", typeset_checks.translucent(png("RGBA", (10, 20, 30, 255))) is False)
    check("완전 투명 화소만 있으면 통과", typeset_checks.translucent(png("RGBA", (0, 0, 0, 0))) is False)
    check("알파 없는 PNG는 통과", typeset_checks.translucent(png("RGB", (10, 20, 30))) is False)
    head = etree.fromstring(
        f'<hh:head {NSMAP}><hh:borderFill id="7"><hc:fillBrush><hc:imgBrush mode="TOTAL">'
        f'<hc:img binaryItemIDRef="bg"/></hc:imgBrush></hc:fillBrush></hh:borderFill></hh:head>')
    files = {"BinData/bg.png": png("RGBA", (10, 20, 30, 128)), "BinData/photo.jpg": jpeg_with_exif(1),
             "BinData/clean.jpg": jpeg_with_exif(0)}
    found = typeset_checks.inspect_typesetting(
        head, [], {"bg": "BinData/bg.png", "photo": "BinData/photo.jpg", "clean": "BinData/clean.jpg"}, files.get)
    check("칸 바탕 그림의 반투명 화소는 고칠 것", [f["type"] for f in found["fix"]] == ["cell_image_translucent"])
    check("GPS 사진은 살펴볼 것(한 장만)", [(f["type"], f["item"]) for f in found["review"]] == [("photo_has_gps", "photo")])
except ImportError:
    check("Pillow 없으면 알 수 없음(None)", typeset_checks.translucent(b"\x89PNG\r\n\x1a\n" + b"\0" * 17 + b"\x06" + b"\0" * 8) is None)

print(f"\n{PASS} passed, {FAIL} failed")
sys.exit(1 if FAIL else 0)
