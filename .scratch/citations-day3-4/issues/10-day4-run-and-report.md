# 10: Day 4 run and Treatment report

**What to build:** `cite` writes a Treatment report under `reports/`, named by Snapshot. One real run on the 8,998 cleaned Judgments produces the committed report. See the [spec](../spec.md).

**Blocked by:** 07, 08

**Status:** resolved

- [x] The report gives the count of each label and the `multi_case` count.
- [x] The report gives the share of Treatment sentences that are linked to a case.
- [x] The report gives the number of distinct Cited Judgments in the corpus with at least one `overruled` Treatment, not only a sentence count.
- [x] The report states that the labels are pattern-only silver labels, and that precision is measured only by the Day 8 audit.
- [x] The Postgres end-to-end test checks the report on the fixture corpus.
- [x] The real-run report is committed. The ticket comments record the headline counts.

## Comments

Real run on 2026-11-12, `legal-agent cite`, extractor version `citations-5`, Snapshot `0679ec43c648`. Report: `reports/treatments-0679ec43c648.md`.

- Judgments parsed: 8,998. Parse errors: 0. Resolved Citations: 304,138. Each has one pattern Treatment row.
- Labels: `followed` 246, `distinguished` 128, `doubted` 46, `overruled` 127, `neutral` 303,591.
- Treatment sentences: 4,673. Linked to a case: 1,185 (25.4%). `multi_case` sentences: 325.
- Distinct Cited Judgments with at least one `overruled` Treatment: 44.
- These are pattern-only silver labels. The Day 8 audit measures their precision.
- The Resolution report from this run is the same as the committed one, so a rerun gives the same result.
- Run time: 1 h 40 min. A rerun was slow because `citations.refers_to` had no index: each deleted Citation scanned the whole table. Migration `0010_citations_refers_to_index.sql` adds the index.

Rerun on 2026-11-12 after the code review fixes (`d2f88d6`), extractor version `citations-6`. Run time: 16 min. The label counts, `multi_case` count and distinct `overruled` count are the same as above. "Linked to a case" now counts only sentences that hold a Resolved Citation: 678 of 4,673 (14.5%), not 1,185 (25.4%).
