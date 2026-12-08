# 18: Parsing comparison

**What to build:** The `legal-agent parsing-eval` command in `eval/parsing_eval.py`, and `reports/parsing-<snapshot_id[:12]>.md`. See the [spec](../spec.md), stories 53–54.

**Blocked by:** 15, 17

**Status:** ready-for-agent

- [ ] For each parse (existing text, and Docling): Citation extraction, Resolution, masking, and BM25 and hybrid search against the same main index.
- [ ] The report gives, for each parse, overall, by decade and by Text quality: Citation count, Resolution rate, Masked cases, and recall@50 with its interval. It also gives the parse time per Judgment and per page.
- [ ] The report states that only the query side changes.
- [ ] The report ends with a recommendation: re-parse the whole corpus, re-parse only a slice, or keep the existing text. It shows the numbers behind it.
- [ ] The report is committed after the real run.
- [ ] Tests come first, end to end on the fixture corpus with a fake parser.
