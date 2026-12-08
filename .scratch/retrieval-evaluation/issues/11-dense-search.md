# 11: Dense channel

**What to build:** The dense channel in the package: embed the query, HNSW search with iterative scan and the strict date filter, and an exact-search mode for the HNSW recall check. See the [spec](../spec.md), stories 33 and 46.

**Blocked by:** 10

**Status:** ready-for-agent

- [ ] HNSW with m 16, ef_construction 64, ef_search 100 and `hnsw.iterative_scan = relaxed_order`.
- [ ] Under a strict date filter that removes most rows, the channel still returns 50 results when 50 exist.
- [ ] An exact mode gives the true nearest chunks, for the comparison in ticket 15.
- [ ] Tests come first, at the Postgres seam, with small fixed vectors, not the model.
