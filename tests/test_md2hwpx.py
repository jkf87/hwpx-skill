#!/usr/bin/env python3
"""md2hwpx.py 회귀 테스트 — py3.9 호환 + 본문 반영 PrvText.

잠그는 버그:
  (1) py3.9에서 `list[...] | None` 어노테이션으로 import 시 크래시 (from __future__ 누락)
  (2) PrvText 미생성 → fill_hwpx check --strict가 raw('빈 페이지')로 차단
  (3) `앞 **굵게** 뒤`의 run 경계 띄어쓰기가 사라져 `앞굵게뒤`로 붙음
  (4) 표 셀의 `\\|`를 셀 구분으로 잘라 내용이 밀리고 마지막 칸이 사라짐
  (5) `-t base`가 --help 선택지에 있는데 build_hwpx 가 거부해 항상 실패

build_hwpx.py(→lxml)를 호출하므로 lxml이 필요하다(test_gonmun과 동일 전제).
사용법: python3 tests/test_md2hwpx.py
"""
import html
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MD2 = ROOT / "scripts" / "md2hwpx.py"
FILL = ROOT / "scripts" / "fill_hwpx.py"

PASS, FAIL = 0, 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ✓ {name}")
    else:
        FAIL += 1
        print(f"  ✗ {name} {detail}")


MD = """# 코드 에이전트 조합 표

소개 문단.

| 하니스 | 모델 | 결과 |
| --- | --- | --- |
| Qwen-Code | Qwen3.6 | 4/5 |
| Claude Code | North Mini Code | 5/5 |
"""


def convert(d, name, md_text, *extra):
    """마크다운을 변환하고 (결과 경로, subprocess 결과)를 돌려준다."""
    src = d / f"{name}.md"
    src.write_text(md_text, encoding="utf-8")
    out = d / f"{name}.hwpx"
    r = subprocess.run(
        [sys.executable, str(MD2), str(src), "-o", str(out), "--no-typeset", *extra],
        capture_output=True, text=True)
    return out, r


def convert_texts(d, name, md_text):
    """변환 결과 section0.xml 의 <hp:t> 텍스트를 순서대로 돌려준다."""
    out, r = convert(d, name, md_text)
    if r.returncode != 0 or not out.is_file():
        return [f"<변환 실패 exit={r.returncode}: {r.stderr.strip()[:200]}>"]
    sec = zipfile.ZipFile(out).read("Contents/section0.xml").decode()
    return [html.unescape(t) for t in re.findall(r"<hp:t>([^<]*)</hp:t>", sec)]


def main():
    with tempfile.TemporaryDirectory() as td:
        d = Path(td)
        md = d / "in.md"
        md.write_text(MD, encoding="utf-8")
        out = d / "out.hwpx"

        # (1) 현재 파이썬에서 크래시 없이 실행 (py3.9 호환)
        r = subprocess.run(
            [sys.executable, str(MD2), str(md), "-o", str(out),
             "--title", "조합 표"],
            capture_output=True, text=True)
        check("md2hwpx 실행 (크래시 없음, exit 0)", r.returncode == 0,
              f"\n    {r.stderr.strip()[:300]}")
        if r.returncode != 0 or not out.is_file():
            print(f"\n{PASS} passed, {FAIL} failed")
            return 1 if FAIL else 0

        # (2) PrvText가 본문을 반영 → check --strict 통과 (raw 아님)
        prv = zipfile.ZipFile(out).read("Preview/PrvText.txt").decode(
            "utf-8", "replace")
        check("PrvText가 본문 반영 (placeholder 아님)",
              len(prv) > 50 and "Qwen-Code" in prv, f"(len={len(prv)})")

        c = subprocess.run(
            [sys.executable, str(FILL), "check", str(out), "--strict"],
            capture_output=True, text=True)
        check("check --strict 통과 (raw 빈 페이지 아님)", c.returncode == 0,
              f"\n    {c.stdout.strip()[:300]}")

        # 표/내용 반영 확인
        sec = zipfile.ZipFile(out).read("Contents/section0.xml").decode()
        check("표(hp:tbl) 생성", sec.count("<hp:tbl") >= 1)
        check("표 셀 내용 반영", "North Mini Code" in sec and "5/5" in sec)

        # (3) 굵게 앞뒤 띄어쓰기 보존 — run 경계의 공백이 strip()으로 사라지면 안 됨
        texts = convert_texts(d, "bold", "앞 **굵게** 뒤\n\n**처음** 굵게와 *기울임* 끝\n")
        check("굵게 앞뒤 공백 보존", ["앞 ", "굵게", " 뒤"] == texts[:3], f"{texts}")
        check("굵게로 시작하는 문단의 뒤 공백 보존",
              ["처음", " 굵게와 기울임 끝"] == texts[3:5], f"{texts}")

        # (4) 표 셀 안의 `\|` 는 셀 구분이 아니라 글자 `|`
        texts = convert_texts(d, "pipe", "| 구분 | 값 |\n|---|---|\n| a \\| b | 3 |\n")
        check("표 셀의 \\| 를 글자로 유지", texts == ["구분", "값", "a | b", "3"], f"{texts}")

        # (5) --help 에 나오는 템플릿은 모두 실제로 변환된다 (base 포함)
        for tpl in ("base", "gonmun", "report", "minutes", "proposal"):
            out_t, r = convert(d, f"tpl-{tpl}", "# 제목\n\n본문.\n", "-t", tpl)
            check(f"-t {tpl} 변환", r.returncode == 0 and out_t.is_file(),
                  f"\n    {r.stderr.strip()[-200:]}")

    print(f"\n{PASS} passed, {FAIL} failed")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
