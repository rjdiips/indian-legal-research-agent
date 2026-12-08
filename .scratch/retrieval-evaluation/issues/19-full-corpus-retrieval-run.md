# 19: Final retrieval comparison, on the full corpus

**What to build:** Nothing new. When `embed` has finished for the whole corpus, run `retrieval-eval` again and commit the report. See the [spec](../spec.md), stories 43–45.

**Blocked by:** 16

**Status:** ready-for-agent

- [ ] `embed` has finished for every Judgment with text.
- [ ] `reports/retrieval-<snapshot_id[:12]>.md` is committed for the full set, with every decade.
- [ ] Record under `## Comments`: the headline numbers from 1990 on, the reranking gain with its interval, whether hybrid beat both single methods, and the disk use against the spec's estimate.
