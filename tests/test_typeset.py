#!/usr/bin/env python3
"""typeset.py 회귀 시험 — 내용 기반 조판 패스.

보는 것: 글자 폭 어림, 묶음 빈칸 규칙, 열 너비 배분, 열 정렬 판정,
조판 패스 뒤 내용 보존·결정론·재실행 안정성, 내어쓰기, 쪽 맨 위 빈 줄.
사용법: python3 tests/test_typeset.py
"""
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import typeset  # noqa: E402

PASS, FAIL = 0, 0
NB = " "


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ✓ {name}")
    else:
        FAIL += 1
        print(f"  ✗ {name} {detail}")


print("[1-2] 칸 낱말·단위·순번 (FIX_1)")
check("두 낱말 짧은 값은 한 덩어리", typeset.cell_words("연수원 1실") == ["연수원\u00a01실"] and typeset.cell_words("학교 수") == ["학교\u00a0수"])
check("둘째 낱말이 길면 나눔", typeset.cell_words("연수원 제2세미나실") == ["연수원", "제2세미나실"])
check("긴 값은 낱말로 나눔", len(typeset.cell_words("수요 조사와 강사 공개 모집")) >= 3)
check("시설·기간 단위도 묶음", typeset.glue_text("본관 3 층 2 실에서 4 주 동안") == "본관 3\u00a0층 2\u00a0실에서 4\u00a0주 동안")
narrow = lambda value: typeset.shortest_line(value, 1000, 10000)  # 약 10자 너비  # noqa: E731
check("가장 짧은 줄 어림", round(typeset.shortest_line("학생 자치회 의견 반영", 1000, 10000) / 1000, 1) == 1.9)
check("칸에서는 가장 짧은 줄이 더 짧아지지 않을 때만 묶음",
      typeset.glue_text("학생 자치회 의견 반영", tail=True, shortest=narrow) == "학생 자치회 의견\u00a0반영"
      and typeset.glue_text("학생 자치회 의견 반영", tail=True) == "학생 자치회\u00a0의견\u00a0반영")
check("순번 열(1..n)은 가운데", typeset.column_alignment(["1", "2", "3", "4"]) == "CENTER")
check("1부터 잇지 않는 정수 열은 오른쪽", typeset.column_alignment(["12", "7", "30"]) == "RIGHT" and typeset.column_alignment(["2", "3", "4"]) == "RIGHT")
check("단위 붙은 수량 열은 오른쪽", typeset.column_alignment(["1명", "2명", "3명"]) == "RIGHT" and typeset.column_alignment(["3층", "12실"]) == "RIGHT")

MD = """# 운영 계획

지역 주민의 평생학습 참여율은 2025년 31.2%에서 2026년 34.8%로 올랐다. 찾아가는 강좌를 월 2회 운영하고 강좌당 정원은 25 명으로 한다 (평생학습연구회, 2026).

- 권역별 학습관 3곳에서 찾아가는 강좌를 운영하고, 강좌마다 수강생 만족도 조사를 실시하여 다음 분기 편성에 반영한다
1. 첫째 항목은 번호로 시작한다

---

## 일정

| 구분 | 내용 | 기간 | 예산(천 원) |
| --- | --- | --- | --- |
| 준비 | 수요 조사와 강사 공개 모집, 권역별 학습관 시설 점검 및 보수 | 2027. 1. 4.~2. 26. | 12,000 |
| 운영 | North Mini Code 강좌 48개 운영 | 2027. 3. 2.~6. 30. | 86,500 |
| 합계 | | | 98,500 |
"""


def section(path):
    return zipfile.ZipFile(path).read("Contents/section0.xml").decode("utf-8")


def header(path):
    return zipfile.ZipFile(path).read("Contents/header.xml").decode("utf-8")


def para_pr(head, pid):
    return re.search(rf'<hh:paraPr id="{pid}".*?</hh:paraPr>', head, re.S).group(0)


def build(tmp, name, *flags):
    source = tmp / "in.md"
    source.write_text(MD, encoding="utf-8")
    out = tmp / name
    run = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "md2hwpx.py"), str(source), "-o", str(out), *flags],
        capture_output=True, text=True,
    )
    assert run.returncode == 0, run.stderr
    return out


print("[1] 글자 폭 어림과 줄 수")
check("한글이 숫자보다 넓다", typeset.char_em("가") > typeset.char_em("1") > typeset.char_em("."))
check("폭은 글자 크기에 비례", typeset.text_width("가나", 2000) == 2 * typeset.text_width("가나", 1000))
check("어절 단위 줄 수", typeset.wrapped_lines("가나다 라마바 사아자", 1000, 3500) == 3)
check("묶인 낱말은 한 덩어리", typeset.wrapped_lines(f"가나다{NB}라마바", 1000, 3500) == 1 + 1)

print("[2] 묶음 빈칸 규칙")
check("수와 단위", typeset.glue_text("정원은 25 명이다") == f"정원은 25{NB}명이다")
check("큰 수 단위", typeset.glue_text("100만 원을 준다") == f"100만{NB}원을 준다")
check("수 없는 금액 단위", typeset.glue_text("예산(천 원)") == f"예산(천{NB}원)" and typeset.glue_text("억 원인 경우") == "억 원인 경우")
check("날짜", typeset.glue_text("2026. 12. 31. 까지") == f"2026.{NB}12.{NB}31. 까지")
check("횟수 앞말", typeset.glue_text("강좌를 월 2회 연다") == f"강좌를 월{NB}2회 연다")
check("인용 연도", typeset.glue_text("있다 (홍길동, 2026).") == f"있다 (홍길동,{NB}2026).")
check("꼬리 낱말은 tail일 때만", typeset.glue_text("편성에 반영 한다") == "편성에 반영 한다")
check("꼬리 낱말 묶음", typeset.glue_text("다음 편성에 반영 한다", tail=True).endswith(f"반영{NB}한다"))
check("글자는 그대로", typeset.glue_text("월 2회, 25 명", tail=True).replace(NB, " ") == "월 2회, 25 명")

print("[3] 열 너비")
wide = typeset.column_widths([10, 60, 20], 150)
check("합이 표 너비", abs(sum(wide) - 150) < 1e-6)
check("남는 폭은 긴 열로", wide[0] == 10 and wide[2] == 20 and wide[1] == 120)
tight = typeset.column_widths([12, 70, 45, 30], 120, [12, 20, 45, 18])
check("모자라도 합이 표 너비", abs(sum(tight) - 120) < 1e-6)
check("최소 너비 아래로 안 감", all(w >= m - 1e-6 for w, m in zip(tight, [12, 20, 45, 18])))
check("갈 수 없는 열은 그대로", abs(tight[2] - 45) < 1e-6)
even = typeset.column_widths([10, 12, 14], 90)
check("짧은 열만 있으면 고르게 늘림", abs((even[1] - even[0]) - 2) < 1e-6)

print("[4] 열 정렬")
check("숫자 열은 오른쪽", typeset.column_alignment(["12,000", "86,500", "4,500"]) == "RIGHT")
check("단위 붙은 수도 숫자", typeset.column_alignment(["30 명", "24 명"]) == "RIGHT")
check("짧은 값은 가운데", typeset.column_alignment(["평생학습과", "권역 학습관"]) == "CENTER")
check("문장은 왼쪽", typeset.column_alignment(["수요 조사와 강사 공개 모집, 시설 점검"]) == "LEFT")

print("[5] 조판 패스")
with tempfile.TemporaryDirectory() as td:
    tmp = Path(td)
    raw = build(tmp, "raw.hwpx", "--no-typeset")
    done = build(tmp, "done.hwpx")
    again = build(tmp, "again.hwpx")
    raw_sec, sec, head = section(raw), section(done), header(done)

    def body(x):
        x = re.sub(r"<hp:(?:nbSpace|tab|lineBreak)\b[^>]*/>", " ", x)
        return re.sub(r"\s+", "", "".join(re.findall(r"<hp:t>(.*?)</hp:t>", x, re.S)))

    check("글 내용 보존", body(raw_sec) == body(sec))
    check("결정론(같은 입력 → 같은 section)", sec == section(again))
    check("칸의 로마자 이름과 긴 낱말 사이 빈칸은 그대로", "North Mini Code" in sec and "수요 조사와 강사 공개 모집" in sec)
    check("칸의 짧은 한글 꼬리 낱말은 앞말에 묶음", "점검<hp:nbSpace/>및<hp:nbSpace/>보수" in sec, re.findall(r"시설[^<]*<?[^<]*", sec)[:1])
    check("칸 안에서도 한 덩어리(날짜·단위 괄호)는 묶음",
          "2027.<hp:nbSpace/>1.<hp:nbSpace/>4.~2.<hp:nbSpace/>26." in sec and "예산(천<hp:nbSpace/>원)" in sec)
    row_heights = [int(h) for h in re.findall(r'<hp:cellSz width="\d+" height="(\d+)"', sec)[::4]]
    cell_margin = re.search(r'<hp:cellMargin [^>]*top="(\d+)" bottom="(\d+)"', sec)
    two_lines = 2 * 1000 * 1.3 + int(cell_margin.group(1)) + int(cell_margin.group(2))
    check("여러 줄 행은 글 높이보다 0.6em 높음", max(row_heights) >= two_lines + 600, f"{row_heights} {two_lines}")
    check("줄글에 묶음 빈칸", "월<hp:nbSpace/>2회" in sec and "25<hp:nbSpace/>명" in sec)

    widths = [int(w) for w in re.findall(r'<hp:cellSz width="(\d+)"', sec)[:4]]
    raw_widths = [int(w) for w in re.findall(r'<hp:cellSz width="(\d+)"', raw_sec)[:4]]
    check("고치기 전은 균등 열", len(set(raw_widths)) == 1)
    check("열 너비 합 유지", sum(widths) == sum(raw_widths), f"{widths}")
    check("긴 글 열이 가장 넓다", widths[1] == max(widths) and widths[0] == min(widths), f"{widths}")
    date_need = typeset.text_width(f"2027.{NB}1.{NB}4.~2.{NB}26.", 1000)
    check("날짜 열은 날짜가 한 줄에 들어감", widths[2] >= date_need, f"{widths[2]} < {date_need}")

    cells = re.findall(r"<hp:tc\b.*?</hp:tc>", sec, re.S)
    def align(cell):
        pid = re.search(r'<hp:p [^>]*paraPrIDRef="(\d+)"', cell).group(1)
        return re.search(r'horizontal="(\w+)"', para_pr(head, pid)).group(1)
    check("머리행 가운데", all(align(c) == "CENTER" for c in cells[:4]))
    check("숫자 열 오른쪽", align(cells[7]) == "RIGHT" and align(cells[11]) == "RIGHT")
    check("문장 열 왼쪽", align(cells[5]) == "LEFT")
    check("칸 문단은 어절 단위", all(
        'breakNonLatinWord="BREAK_WORD"' in para_pr(head, re.search(r'paraPrIDRef="(\d+)"', c).group(1))
        for c in cells))

    def para_of(text):
        return re.search(r'<hp:p [^>]*paraPrIDRef="(\d+)"[^>]*>(?:(?!</hp:p>).)*?' + re.escape(text), sec, re.S).group(1)
    body_pr = para_pr(head, para_of("지역 주민의"))
    check("줄글은 양쪽 정렬 + 글자 단위", 'horizontal="JUSTIFY"' in body_pr and 'breakNonLatinWord="KEEP_WORD"' in body_pr)
    list_pr = para_pr(head, para_of("권역별 학습관"))
    indents = [int(v) for v in re.findall(r'<hc:intent value="(-?\d+)"', list_pr)]
    check("개조식은 왼쪽 정렬 + 어절 단위", 'horizontal="LEFT"' in list_pr and 'breakNonLatinWord="BREAK_WORD"' in list_pr)
    check("개조식 내어쓰기(음수)", indents and all(v < 0 for v in indents), f"{indents}")
    number_pr = para_pr(head, para_of("첫째 항목은"))
    check("번호 항목도 내어쓰기", all(int(v) < 0 for v in re.findall(r'<hc:intent value="(-?\d+)"', number_pr)))

    raw_blank_breaks = len(re.findall(r'<hp:p [^>]*pageBreak="1"[^>]*>\s*<hp:run[^>]*>\s*<hp:t></hp:t>', raw_sec))
    blank_breaks = len(re.findall(r'<hp:p [^>]*pageBreak="1"[^>]*>\s*<hp:run[^>]*>\s*<hp:t/?>(?:</hp:t>)?\s*</hp:run>\s*</hp:p>', sec))
    heading_break = re.search(r'<hp:p [^>]*pageBreak="1"[^>]*>(?:(?!</hp:p>).)*?일정', sec, re.S)
    check("쪽 넘김이 다음 내용 문단으로 옮겨짐", blank_breaks == 0 and heading_break is not None,
          f"(raw {raw_blank_breaks}, after {blank_breaks})")

    twice = tmp / "twice.hwpx"
    twice.write_bytes(done.read_bytes())
    report = typeset.apply_typesetting(twice)
    check("다시 돌려도 내용 보존", report["applied"] and body(section(twice)) == body(sec))
    check("다시 돌려도 열 너비 같음",
          re.findall(r'<hp:cellSz width="(\d+)"', section(twice)) == re.findall(r'<hp:cellSz width="(\d+)"', sec))

    glued = tmp / "glued.hwpx"
    glued.write_bytes(raw.read_bytes())
    typeset.apply_typesetting(glued, glue_cells=False)
    check("glue_cells=False면 칸 글은 원문 그대로",
          "2027. 1. 4.~2. 26." in section(glued) and "예산(천 원)" in section(glued))

    long_md = tmp / "long.md"
    long_md.write_text("# 일정\n\n| 회차 | 과정명 | 장소 |\n| --- | --- | --- |\n" + "".join(
        f"| {i} | 수업 자료 만들기 {i}단계 과정 | 연수원 {i % 3 + 1}실 |\n" for i in range(1, 41)), encoding="utf-8")
    long_raw, long_done, long_inline = tmp / "long_raw.hwpx", tmp / "long.hwpx", tmp / "long_inline.hwpx"
    for target, flags in ((long_raw, ["--no-typeset"]), (long_done, [])):
        subprocess.run([sys.executable, str(ROOT / "scripts" / "md2hwpx.py"), str(long_md), "-o", str(target), *flags],
                       capture_output=True, text=True, check=True)
    def table_flags(path):
        x = section(path)
        return (re.search(r'<hp:tbl [^>]*repeatHeader="(\d)"', x).group(1),
                re.search(r'<hp:pos [^>]*treatAsChar="(\d)"', x).group(1))
    check("생성기는 표를 글자처럼 취급", table_flags(long_raw) == ("0", "1"))
    check("긴 표는 글자처럼 취급을 끄고 머리행 반복(둘을 함께)", table_flags(long_done) == ("1", "0"), str(table_flags(long_done)))
    long_inline.write_bytes(long_raw.read_bytes())
    typeset.apply_typesetting(long_inline, split_long_tables=False)
    check("끄면 두 속성 모두 그대로", table_flags(long_inline) == ("0", "1"), str(table_flags(long_inline)))
    check("짧은 표는 글자처럼 취급 유지", table_flags(done) == ("0", "1"), str(table_flags(done)))
    seq = [c for c in re.findall(r"<hp:tc\b.*?</hp:tc>", section(long_done), re.S)][3]
    seq_pid = re.search(r'paraPrIDRef="(\d+)"', seq).group(1)
    check("순번 열(1..n)은 가운데", 'horizontal="CENTER"' in para_pr(header(long_done), seq_pid))

    validate = subprocess.run([sys.executable, str(ROOT / "scripts" / "validate.py"), str(done)],
                              capture_output=True, text=True)
    check("validate 통과", validate.returncode == 0, validate.stdout[-200:])

print(f"\n{PASS} passed, {FAIL} failed")
sys.exit(1 if FAIL else 0)
