# 13: `search_judgments`: fusion and Judgment ranking

**What to build:** `search_judgments` in the package. It runs BM25, dense and exact-match at the same time, fuses them with RRF (k = 60), and ranks Judgments by their best chunk. It offers BM25-only and hybrid modes. Delete the stubs in `src/legal_agent/retrieval/`. See the [spec](../spec.md), stories 36–37 and 40, and *Implementation Decisions* ("Code homes").

**Blocked by:** 09, 11, 12

**Status:** ready-for-agent

- [ ] The three channels run concurrently (plain async code).
- [ ] RRF with k = 60 is a pure function with unit tests.
- [ ] A Judgment's rank comes from its best chunk. The result holds Judgments, each with its best chunks.
- [ ] BM25-only mode needs no model (G7).
- [ ] `src/legal_agent/retrieval/` is deleted, and nothing imports it.
- [ ] Tests come first, with fake channel results.
