# 17: Parsing sample and Docling re-parse

**What to build:** The fixed sample of 200 Citing Judgments, and the Docling re-parse of their PDFs from the tars, with parse times. Code in `src/legal_agent/parsing/docling_reparse.py`. See the [spec](../spec.md), stories 51–52.

**Blocked by:** 03, 05

**Status:** ready-for-agent

- [ ] The sample holds 200 Citing Judgments that have Masked cases, stratified by decade and Text quality, chosen by stable hash, and committed as a fixed list.
- [ ] Each PDF is read from its tar and parsed with Docling on CPU, one Judgment at a time.
- [ ] The parse time per Judgment and per page is stored.
- [ ] The Docling text is written next to, not over, the existing text. A rerun skips Judgments already parsed by the same Docling version.
- [ ] Tests come first, with a fake parser. No Docling in unit tests.
