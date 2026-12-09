# 20: Fixes from verification 1

**What to build:** Seven fixes that verification 1 (2026-12-09) found before the first long `embed` run. See the [spec](../spec.md), stories 5, 10, 12, 15, 19, 24, 25 and 43, which now include these changes. Do this ticket before ticket 16.

**Blocked by:** none

**Status:** resolved

Ticket 16 (`embed` and the first retrieval comparison) is blocked by this ticket. Each fix has tests that come first.

### 1. Window the long texts (chunker)

Today `chunk_judgment` makes one chunk of the whole text of a Judgment with no numbered paragraphs, and one chunk of the whole headnote. 19,051 of 38,410 Judgments have no numbered paragraphs (median about 3,400 words; 95th percentile about 10,800). 17,960 headnotes are over 400 words. Dense search and the reranker read only 512 tokens, so they see about 10% of these texts.

- [x] The headnote, and the whole text of a Judgment with no numbered paragraphs, split with the same sentence windows (`_windows`, at most 400 words) as long paragraphs. These chunks have paragraph NULL. Sections stay `headnote` and `body`.
- [x] `CHUNKER_VERSION` becomes `"2"`.
- [x] Unit tests: a 3,000-word unnumbered text gives windows of at most 400 words that cover the text in order; a 1,000-word headnote splits the same way; offsets give back the text.

### 2. Masked cases from Judgments with no numbered paragraphs (owner decision, 2026-12-09)

Today these Judgments give no case: 98,329 Resolved Citations are unused, and the decades before the 1990s have 20–490 cases each.

- [x] In a Judgment with no numbered paragraphs, each body window from fix 1 that holds a Resolved Citation to a usable Judgment is a candidate. Its query is the window text, masked as for paragraphs. The Gold set, the date rules and the drop reasons are the same as for paragraphs.
- [x] Use the chunker's windows (one shared function), so the query windows and the index windows are the same.
- [x] `case_id` for a window is the hash of `path`, Opinion and the window's start offset. Add a column for the case's source (`paragraph` or `window`) and the window's offsets, in a new migration. Do not edit `0013`.
- [x] Citations before the first numbered paragraph (headnotes, `Case Law Reference` lists) are still left out.
- [x] The masked report gives the cases by source (`paragraph`, `window`) and by decade.
- [x] `run` runs `chunk` before `mask`, because `mask` needs the windows and the word frequencies (fix 3).

### 3. Stronger `leak_name` check

Verification 1 read 14 queries in which a distinctive word of a Gold party name remains. 8 were real leaks, for example "Shankar Kishanrao khade vs. State of Mahrashtra [CITATION]", "Arulmighu Dhandayudhapaniswamy Thirukoil, Palani, [CITATION]", "Shree Vishal Printers Limited, [CITATION], Jaipur" and "Burmah [CITATION] cases". The name span covers only part of the name, or the court spells it differently. The whole-name check misses these. About 5% of cases are affected.

- [x] A case is also dropped as `leak_name` when any distinctive word of a Gold party name (petitioner or respondent) is in the query, matched as a whole word, case-insensitively.
- [x] A distinctive word has at least 4 letters, is not part of a Generic party (`is_generic`), and has a low document frequency in `chunks`. Compute the frequencies once per `mask` run. Choose the threshold by measurement, and record it with the reason as a named constant.
- [x] Masker version becomes `2`.
- [x] The PRD §11 property test covers distinctive words.
- [x] Record under `## Comments`: the number of cases dropped by the new rule, and a read of 20 dropped cases chosen by stable hash, with the share that are real leaks. If more than a quarter are not leaks, raise the threshold and measure again.

### 4. The same Judgment set inside every channel

`retrieval_eval` removes non-embedded Judgments from the results only after BM25, fusion, expansion and reranking (`retrieval_eval.py` `_run`). In the 2015-on run, BM25 fills its list with older Judgments that are then removed, so BM25 is scored on fewer than 50 results.

- [x] `search_judgments` takes an option that limits every channel to chunks with a vector (`embedding IS NOT NULL`): BM25, exact-match (both resolved citations and section keys), and graph expansion (an added Judgment must have embedded chunks). Dense already has this limit.
- [x] `retrieval-eval` uses the option. It keeps the judgment-level check as a safety net, and the report counts any Judgment that the check removes (it should be 0 or near 0).
- [x] Integration test: with half the fixture chunks embedded, BM25 through `retrieval-eval` returns only embedded Judgments, and returns `limit` of them when that many exist.

### 5. `embed` reads pending chunks by page

`_batch` sorts every pending chunk (about 2 million) to take the next 8, about 250,000 times.

- [x] `embed` reads one page of about 2,000 pending chunk ids, in the same order (newest Judgment first), and embeds them in batches of `--batch-size`. It commits after each batch, as before. It reads the next page with a keyset condition, not by sorting the whole table again.
- [x] Resume after a stop still works, and a chunk is never embedded twice in one run.
- [x] Record under `## Comments` the time to read one page on the real `chunks` table.

### 6. The date filter inside the BM25 index

`decision_date` is not in the `pg_search` index, so Postgres applies the date filter after scoring, and a long OR query may score almost every chunk.

- [x] A new migration rebuilds `chunks_bm25_idx` with `decision_date` in the index, so the filter runs inside the BM25 scan.
- [x] `EXPLAIN` of the BM25 query shows the date filter inside the ParadeDB scan. Add this as an integration test.

### 7. Cached term frequencies for `--max-terms`

`bm25._idf_stats` runs `ts_stat` over every chunk on every query.

- [x] The term frequencies are computed once per process (or stored by `chunk` in a table), not once per query. `mask` (fix 3) uses the same source.
- [x] The BM25 query terms are tokenised the same way as the BM25 index, so the frequencies match the indexed terms.

### At the end

- [x] Rerun `chunk` and `mask` on the real corpus. Commit the new masked report.
- [x] `make test` passes, and the integration tests pass (`-m integration`).
- [x] Record under `## Comments`: the number of chunks and their word lengths (median, 95th percentile, maximum), and the masked cases by decade and by source.

## Comments

Built on 2026-12-09 on the full-corpus Snapshot `0aafe374b5f2` (38,410 cleaned Judgments).

**Fix 1, windows.** `CHUNKER_VERSION` is `"2"`. The headnote and the whole text of a Judgment with no numbered paragraphs are split by the same `_windows` function (at most 400 words, sentence boundaries where possible). Both have paragraph NULL; sections stay `headnote` and `body`.

**Fix 2, window cases.** `mask` reads the body windows from `chunks`, so the query is exactly one index chunk. `case_id` for a window hashes `path|Opinion|window start`. Migration `0015_masked_case_windows.sql` adds `source`, `window_start` and `window_end`, drops `paragraph` NOT NULL, and constrains the two shapes. `0013` is unchanged. `run` now does `chunk` before `mask`.

**Fix 3, distinctive words.** The threshold is `MAX_DISTINCTIVE_DOCUMENTS = 200` in `eval/masking.py`. On the real chunks, the 19,034 party-name words (4+ letters, not Generic) had document frequencies with median 35, p75 145, p90 819. At 200 the rule drops 3,535 cases of the 126,766 candidates; 3,514 of those would otherwise have been kept (3.17%), and the other 21 would have been `too_short` or `leak_citation`. I read 20 dropped cases chosen by stable hash of the query; all 20 were real leaks ("Rajputana", "Titaghur", "Namakkal", "Chiranjit", "Ramjibhai", "Rowther", "Chevella", "Jasani", "Matam" and others). None was a false positive, so I did not raise the limit. The rule costs 3.17% of the cases that would otherwise be kept. The property test in `tests/unit/test_masking.py` covers distinctive words.

**Fix 4, one Judgment set.** `search_judgments(..., embedded_only=True)` puts `embedding IS NOT NULL` inside BM25, both exact-match queries and graph expansion; dense already had it. `retrieval-eval` uses it on every configuration and keeps the Judgment-level check as a safety net. The report gives the number the check removed. The new integration test embeds 60 of 120 matching Judgments and gets 50 embedded results, with 0 removed by the check.

**Fix 5, `embed` pages.** `embed` reads 2,000 pending chunk ids, then walks later pages with a keyset on `(decision_date, path, ordinal)` in the same newest-first order. On the real 939,153-chunk table one page read takes about 0.035 s (0.033–0.037 s over three warm reads). Tests cover a small page size, a stop-and-restart with no chunk embedded twice, and the existing resume and order checks.

**Fix 6, date filter in the index.** Migration `0017_chunks_bm25_date.sql` rebuilds `chunks_bm25_idx` with `decision_date`. `EXPLAIN (FORMAT JSON)` shows the `range` on `decision_date` inside the ParadeDB scan's Tantivy query; `tests/integration/test_bm25.py` asserts it.

**Fix 7, cached frequencies.** Migration `0016_chunk_terms.sql` adds `chunk_terms(term, ndoc)` and `chunk_stats(total_documents)`. `chunk` rebuilds both from `text::pdb.unicode_words`, the index's own tokenizer, so BM25 query terms and `mask`'s party words match the indexed terms (`bank's` stays one token, `co-operative` splits). BM25 reads frequencies for its query terms; `mask` reads the whole map once per run. `ts_stat` no longer runs per query.

**Real-corpus rerun.** 939,153 chunks from 38,410 Judgments: 609,226 numbered body chunks, 234,276 unnumbered-body windows and 95,651 headnote chunks. Words per chunk: median 261, 95th percentile 397, maximum 400. `chunk` took 48m13s including the `chunk_terms` build; `mask` took 2m42s.

Masked cases: 107,257, with 166,208 Gold Judgments. By source: `paragraph` 72,915, `window` 34,342. By decade of the Citing Judgment: 1950s 1,262; 1960s 4,278; 1970s 4,760; 1980s 5,099; 1990s 9,686; 2000s 20,734; 2010s 32,244; 2020s 29,194. Dropped: `leak_name` 18,217 (of which 3,535 by the distinctive word), `leak_citation` 6, `too_short` 1,286. `cited_not_earlier` 401.

`make test` passes (397 tests). `pytest -m integration` passes (132 tests). The report is `reports/masked-0aafe374b5f2.md`.
