# 07: Chunks and the BM25 index

**What to build:** A pure chunker in the package (`search/`), migration `0014_chunks.sql` with the `pg_search` BM25 index, and the `legal-agent chunk` command, also run by `run` after `mask`. See the [spec](../spec.md), stories 23–25 and 27, and the schema in *Implementation Decisions*.

**Blocked by:** 01

**Status:** ready-for-agent

- [ ] One chunk for each numbered paragraph. A paragraph over 400 words splits at sentence boundaries into parts of at most 400 words, each with its paragraph number.
- [ ] The text before the first numbered paragraph is one chunk with section `headnote`. Other chunks have section `body`.
- [ ] Offsets give back the chunk text from the cleaned file.
- [ ] A rerun replaces the Snapshot's chunks in one transaction and keeps existing vectors for chunks whose text and `chunker_version` did not change.
- [ ] Tests come first: the pure chunker as unit tests; BM25 finding a chunk by a rare word, with the date filter, at the Postgres seam.
