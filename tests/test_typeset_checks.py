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

print(f"\n{PASS} passed, {FAIL} failed")
sys.exit(1 if FAIL else 0)
