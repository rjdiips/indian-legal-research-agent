# 10: Day 4 run and Treatment report

**What to build:** `cite` writes a Treatment report under `reports/`, named by Snapshot. One real run on the 8,998 cleaned Judgments produces the committed report. See the [spec](../spec.md).

**Blocked by:** 07, 08

**Status:** ready-for-agent

- [ ] The report gives the count of each label and the `multi_case` count.
- [ ] The report gives the share of Treatment sentences that are linked to a case.
- [ ] The report gives the number of distinct Cited Judgments in the corpus with at least one `overruled` Treatment, not only a sentence count.
- [ ] The report states that the labels are pattern-only silver labels, and that precision is measured only by the Day 8 audit.
- [ ] The Postgres end-to-end test checks the report on the fixture corpus.
- [ ] The real-run report is committed. The ticket comments record the headline counts.
