#!/usr/bin/env python3
"""page_review.py · render_hwpx.py(rhwp 엔진) 회귀 시험.

보는 것: 쪽 SVG에서 줄 묶기·꼬리 줄·채움 비율을 읽는가, 엔진 인자가 기존
한컴 경로를 바꾸지 않는가, node가 있으면 내장 rhwp로 쪽 SVG가 나오는가.
사용법: python3 tests/test_page_review.py
"""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import page_review  # noqa: E402
import render_hwpx  # noqa: E402

PASS, FAIL = 0, 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ✓ {name}")
    else:
        FAIL += 1
        print(f"  ✗ {name} {detail}")


def text_line(text, x, y, size=13.3):
    return "".join(
        f'<text x="{x + i * size:.1f}" y="{y}" font-size="{size}">{c}</text>'
        for i, c in enumerate(text)
    )


def svg(*parts):
    return '<svg><defs></defs>' + "".join(parts) + "</svg>"


print("[1] 줄 묶기와 꼬리 줄")
page = svg(text_line("강좌마다수강생만족도조사를", 100, 300), text_line("실시", 100, 320))
lines = page_review.lines(page)
check("기준선이 같으면 한 줄", [line["text"] for line in lines] == ["강좌마다수강생만족도조사를", "실시"])
tails = page_review.tail_lines(page, 0, 1000)
check("두 글자만 넘어간 줄을 찾음", len(tails) == 1 and tails[0]["tail"] == "실시")
full = svg(text_line("강좌마다수강생만족도조사를", 100, 300), text_line("실시하여다음분기에반영", 100, 320))
check("긴 둘째 줄은 꼬리 줄이 아님", page_review.tail_lines(full, 0, 1000) == [])
far = svg(text_line("강좌마다수강생만족도조사를", 100, 300), text_line("실시", 100, 420))
check("멀리 떨어진 줄은 다른 문단", page_review.tail_lines(far, 0, 1000) == [])

print("[2] 내용 끝 높이")
boxed = svg(text_line("가나다", 100, 200), '<rect x="90" y="180" width="300" height="400"/>')
check("표 테두리 끝까지 내용으로 봄", page_review.content_bottom(boxed, 100, 1000) == 580)
check("본문 밖은 세지 않음", page_review.content_bottom(boxed, 100, 500) == 202)

print("[3] 엔진 인자")
with tempfile.TemporaryDirectory() as td:
    tmp = Path(td)
    source = tmp / "a.hwpx"
    source.write_bytes(b"x")
    try:
        render_hwpx.render_document(source, tmp / "o", engine="other")
        check("모르는 엔진 거부", False)
    except ValueError:
        check("모르는 엔진 거부", True)
    with mock.patch.object(render_hwpx.shutil, "which", return_value=None):
        report = render_hwpx.render_document(source, tmp / "o2", expected_pages=2)
    check("기본 엔진은 한컴 경로 그대로", report["status"] == "not_run" and report["page_count_check"]["ok"] is None)
    with mock.patch.object(render_hwpx.shutil, "which", return_value=None):
        report = render_hwpx.render_document(source, tmp / "o3", engine="rhwp")
    check("node 없으면 rhwp는 not_run", report["status"] == "not_run" and report["engine"] == "rhwp")

print("[4] 내장 rhwp 실제 렌더")
if not shutil.which("node"):
    print("  - node 없음: 건너뜀")
else:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        md = tmp / "in.md"
        md.write_text(
            "# 제목\n\n본문 문단이다.\n\n| 구분 | 내용 |\n| --- | --- |\n| 가 | 나 |\n\n---\n\n## 둘째 쪽\n\n끝 문단이다.\n",
            encoding="utf-8",
        )
        out = tmp / "doc.hwpx"
        run = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "md2hwpx.py"), str(md), "-o", str(out)],
            capture_output=True, text=True,
        )
        check("문서 생성", run.returncode == 0 and out.is_file(), run.stderr[-200:])
        with mock.patch.object(render_hwpx, "_find_chrome", return_value=None):
            report = render_hwpx.render_document(out, tmp / "render", expected_pages=2, engine="rhwp")
        check("쪽 SVG 2장", report.get("pages") == 2 and len(report.get("page_svgs", [])) == 2, str(report.get("message")))
        check("쪽 수 대조 통과", report["page_count_check"]["ok"] is True)
        check("브라우저 없으면 partial(SVG와 지표만)", report["status"] == "partial" and report["ok"] is False)
        review = report.get("page_review", {})
        fills = [p["fill"] for p in review.get("pages", [])]
        check("쪽마다 채움 비율", len(fills) == 2 and all(0 < f <= 1.05 for f in fills), str(fills))
        check("일찍 끊은 쪽을 알림", any(f["code"] == "page_underfull" for f in review.get("findings", [])))
        check("render.json 저장", (tmp / "render" / "render.json").is_file())
        check("시각 승인은 하지 않음", report["visual_review"]["status"] == "not_run")

        long_md = tmp / "long.md"
        long_md.write_text("# 일정\n\n| 회차 | 과정명 |\n| --- | --- |\n" + "".join(
            f"| {i} | 수업 자료 만들기 {i}단계 과정 |\n" for i in range(1, 61)) + "\n표 뒤의 문단이다.\n", encoding="utf-8")
        long_out = tmp / "long.hwpx"
        subprocess.run([sys.executable, str(ROOT / "scripts" / "md2hwpx.py"), str(long_md), "-o", str(long_out)],
                       capture_output=True, text=True, check=True)
        before = long_out.read_bytes()
        with mock.patch.object(render_hwpx, "_find_chrome", return_value=None):
            report = render_hwpx.render_document(long_out, tmp / "render_long", engine="rhwp")
        check("쪽을 넘는 표: 미리보기 보정을 기록", len(report.get("rhwp_adjustments", [])) == 1, str(report.get("rhwp_adjustments")))
        check("원본 파일은 그대로", long_out.read_bytes() == before)
        check("미리보기 사본은 남기지 않음", not (tmp / "render_long" / ".rhwp-preview.hwpx").exists())
        last = (tmp / "render_long" / report["svgs"][-1]).read_text(encoding="utf-8")
        check("표 뒤 문단이 쪽 안에 그려짐", report["pages"] >= 2 and any(
            "표뒤의문단이다" in line["text"] and line["y"] < report["height"] for line in page_review.lines(last)))
        with mock.patch.object(render_hwpx, "_find_chrome", return_value=None):
            short = render_hwpx.render_document(out, tmp / "render_short", engine="rhwp")
        check("표가 쪽을 넘지 않는 문서는 보정 없음", "rhwp_adjustments" not in short)

print(f"\n{PASS} passed, {FAIL} failed")
sys.exit(1 if FAIL else 0)
