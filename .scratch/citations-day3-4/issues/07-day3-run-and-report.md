# 07: Day 3 run and Resolution report

**What to build:** `legal-agent run` includes `cite` after cleaning. `cite` writes a Resolution report under `reports/`, named by Snapshot like the corpus report. One real run on the 8,998 cleaned Judgments produces the committed report. See the [spec](../spec.md).

**Blocked by:** 04, 06

**Status:** resolved

- [x] The report gives the Resolution rate by method, by decade (by Decision date) and by Citation category, both for `supreme_court` alone and for all categories.
- [x] The report gives the share of Citations that are Supra mentions or Short names, and how many of them resolved.
- [x] The report gives the crosswalk size, the dropped conflicts, the Ambiguous citation count and the parse-error count.
- [x] The report states the known limit: string matches can be wrong from OCR (5 of 373 in the gate), and no correction is applied.
- [x] The Postgres end-to-end test checks the report on the fixture corpus.
- [x] The real-run report is committed. The ticket comments record the headline rates.

## Comments

Real run on 2026-11-12, `legal-agent cite`, extractor version `citations-5`, Snapshot `0679ec43c648`. Report: `reports/citations-0679ec43c648.md`.

- Judgments parsed: 8,998. Parse errors: 0. Run time: 42 min (parsing is most of it; `2015_13_1_1056` alone takes about 1 min).
- Citations: 521,429. Resolved: 304,138 (58.3%).
- `supreme_court` alone: 194,447 of 224,524 resolved (86.6%). 2010s 85.7%, 2020s 87.1%.
- All categories by decade: 2010s 55.2%, 2020s 60.2%.
- By method (all categories): `string` 85,108; `parallel` 46,686; `crosswalk` 57,316; `name` 62,913; `supra` 19,126; `short_name` 32,989. Unresolved 217,291 (41.7%).
- Supra mentions: 38,350 (7.4% of all), 19,126 resolved. Short names: 84,480 (16.2%), 32,989 resolved.
- Crosswalk: 14,443 entries, 215 conflicts dropped.
- Ambiguous citations: 35,842 (mentions 25,573, case names 8,083, strings 2,186).
- Odd, not fixed: OCR-damaged AIR court codes (`AIR 1963 SC J 760`) and `AIR 2025 Supreme Court 913` get `high_court`. 13 `high_court` strings resolve by `parallel` this way.

Rerun on 2026-11-12 after the code review fixes (`d2f88d6`), extractor version `citations-6`. Run time: 16 min. The counts are the same as above: the INSC space fix and the crosswalk Snapshot fix added no Resolutions in this corpus. The report now states its scope and that the `supreme_court` rate covers citation strings only.
