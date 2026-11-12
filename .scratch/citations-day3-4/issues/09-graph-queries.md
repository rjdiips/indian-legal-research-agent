# 09: Graph queries

**What to build:** Two package functions over a Postgres connection. The Day 9 MCP server will wrap them. See the [spec](../spec.md).
- `get_citations(id, direction, as_of_date)`: the cases a Judgment cites (`out`), or the Judgments that cite it (`in`).
- `get_treatment(id, as_of_date)`: the Treatments that later Judgments gave a case, each with its label, source, Treatment sentence and Citing Judgment.

For `in` and for `get_treatment`, only Citing Judgments decided on or before `as_of_date` count. Results are grouped by Judgment, so one Judgment with several Citations of a case shows once.

**Blocked by:** 08

**Status:** ready-for-agent

- [ ] `get_citations` returns each Citation's place and method, grouped by Cited or Citing Judgment.
- [ ] An `as_of_date` before a Citing Judgment's Decision date leaves that Judgment out. A date on or after includes it.
- [ ] `get_treatment` returns `unknown` when a case has no non-`neutral` Treatment, never "good law".
- [ ] A Citing Judgment with no Decision date is left out of any `as_of_date` result and counted.
- [ ] Tests come first, at the Postgres seam, on the fixture corpus.
