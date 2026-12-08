# 09: BM25 channel

**What to build:** The BM25 channel in the package: query building, the `pg_search` query, the strict date filter, and chunk results. See the [spec](../spec.md), stories 27 and 32.

**Blocked by:** 07

**Status:** ready-for-agent

- [ ] The query uses every term after stop words are removed.
- [ ] A setting limits the query to the 32 terms with the highest IDF. It is off by default. Ticket 16 turns it on only if p95 latency is over 1 second, and the report says so.
- [ ] Results hold only chunks of Judgments with `decision_date < as_of_date`.
- [ ] The channel works with no model installed (G7).
- [ ] Tests come first, at the Postgres seam.
