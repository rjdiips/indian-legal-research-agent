# 15: Metrics and the retrieval comparison

**What to build:** Pure metrics in `eval/metrics.py`, the `legal-agent retrieval-eval` command in `eval/retrieval_eval.py`, and `reports/retrieval-<snapshot_id[:12]>.md`. See the [spec](../spec.md), stories 41–50.

**Blocked by:** 06, 14

**Status:** ready-for-agent

- [ ] recall@50 (share of the Gold set in the top 50), nDCG@10 (binary relevance) and MRR (first Gold Judgment) are pure functions with hand-computed unit tests.
- [ ] 95% bootstrap intervals (1,000 resamples over cases, fixed seed) for each value, and paired intervals for the reranker and expansion gains.
- [ ] BM25, dense and hybrid run on all Masked cases. Hybrid, hybrid plus reranker and plus graph expansion also run on one stable-hash sample of 2,000 cases.
- [ ] Every configuration searches the same set of fully embedded Judgments. The report states the set. Cases with a Gold Judgment outside it are left out and counted.
- [ ] Results by decade of the Citing Judgment, all decades, with a headline number from 1990 on. A second table gives recall@50 by decade of the Gold Judgment.
- [ ] The HNSW recall against exact search, on the 2,000-case sample.
- [ ] Latency: 200 cases one at a time after 10 warm-up cases, p50 and p95 per stage, with the device, CPU model, threads and load. This section is marked as machine-dependent.
- [ ] The share of queries with a statute-section key, and the note that the citation-string part has no effect on Masked cases.
- [ ] Disk use by item, from ticket 02.
- [ ] No timestamps outside the latency section.
- [ ] Tests come first: pure metrics as unit tests; the command end to end on the fixture corpus, with fake models.
