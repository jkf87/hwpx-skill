# Third-Party Notices

## pblsketch/k-teacher-skills

- Source: https://github.com/pblsketch/k-teacher-skills
- Reference commit: `e99694df5899be83a4c17bf25370170d9c59906c`
- License: MIT
- Copyright notice: Copyright (c) 2026 wnsdl

`scripts/html2hwpx.py` adapts the public K-Teacher student-worksheet color tokens and semantic component language for native HWPX tables and paragraphs. The HTML parser, intermediate design-plan XML, OWPML renderer, and validation integration are independently implemented for this repository; upstream renderer code and skill prose are not copied.

The upstream MIT license permits use, modification, and redistribution provided that its copyright and permission notice are retained in copies or substantial portions. The retained license text is in [`licenses/k-teacher-skills-LICENSE.txt`](licenses/k-teacher-skills-LICENSE.txt); the upstream copy is also available as [`LICENSE`](https://github.com/pblsketch/k-teacher-skills/blob/main/LICENSE).

## chrisryugj/kordoc

- Source: https://github.com/chrisryugj/kordoc
- Reference version: `4.9.0`
- License: MIT
- Copyright notice: Copyright (c) 2026 chrisryugj

`scripts/doc_spec.py` 의 문서 구조 규약 — 독립 표지 쪽, 장 제목으로 만드는 목차 쪽,
목록 들여쓰기 깊이를 계층 기호에 대응시키는 방식 — 은 kordoc 의 공문서 프리셋에서
관찰한 편집 관행을 참고했다. 레퍼런스 분석·조판 엔진, 템플릿 추출, 품질 검문은 이
저장소에서 독자적으로 구현했으며 upstream 코드는 복사하지 않았다.

The upstream MIT license permits use, modification, and redistribution provided that
its copyright and permission notice are retained in copies or substantial portions.
The retained license text is in [`licenses/kordoc-LICENSE.txt`](licenses/kordoc-LICENSE.txt).

## yoorrard/hangeul-gosu

- Source: https://github.com/yoorrard/hangeul-gosu
- Reference version: `3.6.1` (commit `c048840`)
- License: MIT
- Copyright notice: Copyright (c) 2026 유영재 (yoorrard)

다음 파일은 hangeul-gosu 의 문서 품질 규칙을 원리로 추상화해 옮겼다. 특정 양식·샘플·기관에
묶인 값(프리셋, 테마, 갈래별 짜임, 말뭉치 통계)은 가져오지 않았다.

- `scripts/typeset.py` — 글자 폭 어림표(`engine/hwpx.py` 의 `_CW`·`est_mm`), 내용 기반 열 너비
  규칙(`engine/gosu.py` 의 `_auto_cols`), 묶음 빈칸 규칙(`engine/hwpx.py` 의 `glue_tail`·`p`)을
  고쳐 옮겼다. 열 너비는 「가장 긴 낱말 너비」 하한을 더해 다시 짰다.
- `scripts/typeset_checks.py` — `tools/lint_hwpx.py`, `lint_lines.py`, `check_print.py`,
  `check_design.py`, `check_numbers.py`, `check_official.py` 의 점검 기준을 옮겼다.
- `scripts/page_review.py` — `tools/svgtext.py`, `pagetext.py`, `tails.py` 의 쪽 SVG 읽기와
  꼬리 줄 판정을 옮겼다.
- `references/typesetting-principles.md` — `rules/` 와 `refs/` 문서의 원리를 다시 썼다.

The upstream MIT license permits use, modification, and redistribution provided that
its copyright and permission notice are retained in copies or substantial portions.
The retained license text is in [`licenses/hangeul-gosu-LICENSE.txt`](licenses/hangeul-gosu-LICENSE.txt).
