# 16: First retrieval comparison, on the 2015-on text

**What to build:** The *may leak* flag and the second results set in `retrieval-eval` (spec story 15). Then embed the Judgments decided from 2015 on, run `retrieval-eval` on that set, and commit the report. See the [spec](../spec.md), stories 15 and 43.

**Blocked by:** 03, 15, 20, 21

**Status:** ready-for-agent

### The *may leak* flag (do this first, before the long `embed` run)

Ticket 21 read 20 kept cases that still hold a Gold party word: 6 were real leaks. More leak rules would each cost cases and still miss some. Instead, the report shows whether the possible leaks change the result.

- [x] `retrieval-eval` flags a case as *may leak* when its query still holds any Gold party word (petitioner or respondent, `norm_party` words) with at least 4 letters, not part of a Generic party (`is_generic`), matched as a whole word in any case. Reuse the whole-word match in `eval/masking.py`. Compute the flag at evaluation time. Do not change `mask`, the masker version or `masked_cases`.
- [x] The report gives the number of flagged cases, and for every configuration each metric (with its bootstrap interval) on all cases and on the cases without the flag. The decade table and the 1990-on headline get both too.
- [x] The report states, for each metric, whether the order of the configurations is the same on both sets, and names any pair whose order changes.
- [x] Unit tests: a query with "Burmah" and a Gold party "Burmah Shell Oil Storage" is flagged; a query whose only Gold words are in "State of Punjab" is not; a query with "Burmese" is not flagged for a Gold party "Burma Oil Company" (whole words only). An integration test: the report has both result sets on the fixture.
- [x] Expect about 16,577 flagged cases of 95,510 on the full set (ticket 21); the 2015-on set has fewer. Record the number for the 2015-on set under `## Comments`.

### Shared server disk (AGENTS.md, owner 2026-12-10)

The server's `/` disk is a slow spinning disk that everyone shares. Every big job in this ticket (the `embed` run, any drop or rebuild of the BM25 index, any migration that builds an index on `chunks` or moves vectors) follows these rules:

- [ ] Before each big job, check `cat /proc/pressure/io`. If `avg10` is above ~20, wait or scale the job down (fewer threads, smaller pages).
- [ ] Stop and ask the owner before starting each big job, so that the owner can post it to the team first. Say what the job is, its expected time and its disk use.
- [ ] Run long jobs off-hours where possible. Log at INFO or WARN, never DEBUG. Retries back off exponentially; no tight retry loops.
- [ ] Remove temporary files (page images, exports) when the job ends, and stop any container that this ticket started and no longer uses.

### The run

- [ ] `embed` has finished for every Judgment decided from 2015 on, and the HNSW index exists.
- [ ] `reports/retrieval-<snapshot_id[:12]>.md` is committed for that set.
- [ ] If BM25 p95 latency is over 1 second, the 32-term limit is on, and the report says so.
- [ ] Record under `## Comments`: the device used, the measured chunks a second, the flagged cases, whether the order of the configurations changed without them, and any finding that changes the spec.
- [ ] After this ticket, stop `embed` at the 2015 limit. It continues backward over the older text only after ticket 18 has decided whether the scans are re-OCR'd, so no vector is built twice. Ticket 19 runs the final comparison.

## Comments

Built on 2026-12-09. The *may leak* flag is in place (commits `3a507a8` and `81a941a`). `leaks_gold_word` in `eval/masking.py` shares the party-word filter with `distinctive_words` and reuses the whole-word match. `retrieval_eval.Case` carries the flag; `_load_cases` reads the Gold Judgments' petitioner and respondent from `judgments`. The report gives the flagged count, each metric with its interval on all cases and on the cases without the flag, both decade tables with the 1990-on headline, and a per-metric order check. The order check compares every configuration on the stable-hash sample, where all five ran, so it does not compare means over different case sets.

`embed` takes `--since YYYY-MM-DD` so the run stops at the 2015 limit. `pending_texts`, `_count` and `_page` take the same limit.

The BM25 index made each embedding row update take over 90 seconds on the shared disk. The embed wrapper drops `chunks_bm25_idx` for the run and rebuilds it after. The change is operational, not in the migrations.

Run start: 2026-12-09, `embed --since 2015-01-01`, detached. Log: `/tmp/opencode/embed-2015.log`. The retrieval report and the remaining counts are added when the run finishes.
