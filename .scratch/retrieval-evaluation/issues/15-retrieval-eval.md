# 15: Metrics and the retrieval comparison

**What to build:** Pure metrics in `eval/metrics.py`, the `legal-agent retrieval-eval` command in `eval/retrieval_eval.py`, and `reports/retrieval-<snapshot_id[:12]>.md`. See the [spec](../spec.md), stories 41–50.

**Blocked by:** 06, 14

**Status:** resolved

- [x] recall@50 (share of the Gold set in the top 50), nDCG@10 (binary relevance) and MRR (first Gold Judgment) are pure functions with hand-computed unit tests.
- [x] 95% bootstrap intervals (1,000 resamples over cases, fixed seed) for each value, and paired intervals for the reranker and expansion gains.
- [x] BM25, dense and hybrid run on all Masked cases. Hybrid, hybrid plus reranker and plus graph expansion also run on one stable-hash sample of 2,000 cases.
- [x] Every configuration searches the same set of fully embedded Judgments. The report states the set. Cases with a Gold Judgment outside it are left out and counted.
- [x] Results by decade of the Citing Judgment, all decades, with a headline number from 1990 on. A second table gives recall@50 by decade of the Gold Judgment.
- [x] The HNSW recall against exact search, on the 2,000-case sample.
- [x] Latency: 200 cases one at a time after 10 warm-up cases, p50 and p95 per stage, with the device, CPU model, threads and load. This section is marked as machine-dependent.
- [x] The share of queries with a statute-section key, and the note that the citation-string part has no effect on Masked cases.
- [x] Disk use by item, from ticket 02.
- [x] No timestamps outside the latency section.
- [x] Tests come first: pure metrics as unit tests; the command end to end on the fixture corpus, with fake models.

## Comments

Built on 2026-12-09. `eval/metrics.py` holds recall@50, nDCG@10, MRR and the fixed-seed bootstrap over cases. `eval/retrieval_eval.py` runs BM25, dense and hybrid on every eligible case, and hybrid plus reranker and plus graph expansion on the stable-hash sample. Every setup searches the same fully embedded set. The report has the paired gains, results by decade of the Citing and Gold Judgment, HNSW recall against exact dense search, the latency section, the statute-key share, disk use, and no timestamps. `legal-agent retrieval-eval` takes `--sample-size`, `--latency-cases` and `--max-terms`, and switches BM25 to the 32 rarest terms when its p95 is over 1 second. Tests: `tests/unit/test_metrics.py` and `tests/integration/test_retrieval_eval.py` (fake models).
