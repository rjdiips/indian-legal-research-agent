# 18: Parsing comparison

**What to build:** The `legal-agent parsing-eval` command in `eval/parsing_eval.py`, and `reports/parsing-<snapshot_id[:12]>.md`. See the [spec](../spec.md), stories 53–54.

**Blocked by:** 15, 17

**Status:** ready-for-human

- [x] For each parse (existing text, and Docling): Citation extraction, Resolution, masking, and BM25 and hybrid search against the same main index.
- [x] The report gives, for each parse, overall, by decade and by Text quality: Citation count, Resolution rate, Masked cases, and recall@50 with its interval. It also gives the parse time per Judgment and per page.
- [x] The report states that only the query side changes.
- [x] The report ends with a recommendation: re-parse the whole corpus, re-parse only a slice, or keep the existing text. It shows the numbers behind it.
- [ ] The report is committed after the real run.
- [x] Tests come first, end to end on the fixture corpus with a fake parser.

## Comments

Code built on 2026-12-09. `eval/parsing_eval.py` re-parses the fixed sample, measures Citation count and Resolution for both parses, rebuilds the Docling-side queries by masking, and runs BM25 and hybrid on the same main index. The report gives overall, decade and Text-quality tables, the parse time per Judgment and page, and a recommendation. The Docling-side Resolution is in memory and uses the same string, parallel, name and link methods as `cite`; it leaves out the crosswalk, which needs saved Citations. Tests: `tests/integration/test_parsing_eval.py` with a fake parser.

The real report is not committed yet: `chunks` has no vectors, so the hybrid side needs the `embed` run of ticket 16, and Docling needs the `models` extra. That is the open box above.
