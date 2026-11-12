# 07: Day 3 run and Resolution report

**What to build:** `legal-agent run` includes `cite` after cleaning. `cite` writes a Resolution report under `reports/`, named by Snapshot like the corpus report. One real run on the 8,998 cleaned Judgments produces the committed report. See the [spec](../spec.md).

**Blocked by:** 04, 06

**Status:** ready-for-agent

- [ ] The report gives the Resolution rate by method, by decade (by Decision date) and by Citation category, both for `supreme_court` alone and for all categories.
- [ ] The report gives the share of Citations that are Supra mentions or Short names, and how many of them resolved.
- [ ] The report gives the crosswalk size, the dropped conflicts, the Ambiguous citation count and the parse-error count.
- [ ] The report states the known limit: string matches can be wrong from OCR (5 of 373 in the gate), and no correction is applied.
- [ ] The Postgres end-to-end test checks the report on the fixture corpus.
- [ ] The real-run report is committed. The ticket comments record the headline rates.
