# 16: First retrieval comparison, on the 2015-on text

**What to build:** Nothing new. Embed the Judgments decided from 2015 on, and run `retrieval-eval` on that set. Commit the report. See the [spec](../spec.md), story 43.

**Blocked by:** 03, 15, 20

**Status:** ready-for-agent

- [ ] `embed` has finished for every Judgment decided from 2015 on, and the HNSW index exists.
- [ ] `reports/retrieval-<snapshot_id[:12]>.md` is committed for that set.
- [ ] If BM25 p95 latency is over 1 second, the 32-term limit is on, and the report says so.
- [ ] Record under `## Comments`: the device used, the measured chunks a second, and any finding that changes the spec.
- [ ] After this ticket, `embed` continues backward over the older text. Ticket 19 runs the final comparison.
