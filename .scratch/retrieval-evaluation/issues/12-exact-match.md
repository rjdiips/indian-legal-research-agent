# 12: Exact-match channel

**What to build:** The exact-match channel in the package: citation strings in the query, found and resolved with the existing extractor and resolver, ranked first; and statute-section keys in the query, matched against `chunks.section_keys`. See the [spec](../spec.md), stories 34–35.

**Blocked by:** 08

**Status:** ready-for-agent

- [ ] A query that holds a resolvable citation string returns that Judgment first, if it was decided before `as_of_date`.
- [ ] A query that mentions "Sec. 438 Cr.P.C." returns chunks with the key `crpc-1973:438`, under the date filter.
- [ ] A query with neither returns no results, not an error.
- [ ] Tests come first, at the Postgres seam.
