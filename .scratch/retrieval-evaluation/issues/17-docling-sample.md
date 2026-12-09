# 17: Parsing sample and Docling re-parse

**What to build:** The fixed sample of 200 Citing Judgments, and the Docling re-parse of their PDFs from the tars, with parse times. Code in `src/legal_agent/parsing/docling_reparse.py`. See the [spec](../spec.md), stories 51–52.

**Blocked by:** 03, 05

**Status:** resolved

- [x] The sample holds 200 Citing Judgments that have Masked cases, stratified by decade and Text quality, chosen by stable hash, and committed as a fixed list.
- [x] Each PDF is read from its tar and parsed with Docling on CPU, one Judgment at a time.
- [x] The parse time per Judgment and per page is stored.
- [x] The Docling text is written next to, not over, the existing text. A rerun skips Judgments already parsed by the same Docling version.
- [x] Tests come first, with a fake parser. No Docling in unit tests.

## Comments

Built on 2026-12-09. `src/legal_agent/parsing/parsing_sample.json` is the committed list of 200 paths, selected from the current `masked_cases` by decade and Text quality with the stable hash. `parse_sample` reads each PDF from its Reporter year's tar, parses one Judgment at a time, and writes the text and a JSON sidecar with pages, seconds and seconds per page under `text/docling/`. It never writes over the cleaned text. A rerun skips the same Docling version. Tests: `tests/unit/test_docling_reparse.py` (fake parser and a small tar) and `tests/integration/test_parsing_sample.py`.
