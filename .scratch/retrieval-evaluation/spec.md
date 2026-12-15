# Retrieval and its evaluation: masked test cases, search, retrieval comparison, parsing comparison

Status: ready-for-agent

Written on 2026-12-07 from PRD-004 0.7 §5 ("Retrieval: citation masking"), §7 ("Non-naive RAG", "Parallel research"), §8, §10 ("Retrieval comparison", "Parsing comparison") and §11. The owner settled every decision in a grilling session on 2026-12-07. This spec replaces `.scratch/masked-retrieval-day5/`. See [GLOSSARY.md](../../GLOSSARY.md) (sections *Citations* and *Evaluation*) and [ADR-0001](../../docs/adr/0001-postgres-in-docker-single-store.md).

## Problem Statement

The project has a corpus, cleaned text with Pinpoint paragraphs, and a resolved citation graph. It has no search, and no way to measure search.

PRD G1 asks for recall@50, nDCG@10 and MRR on masked citations, with a reranking gain. PRD §10 asks for five search setups in one comparison:
- BM25;
- dense;
- hybrid;
- hybrid plus reranker, with latency;
- plus graph expansion.

The results must be given by decade. PRD §10 also asks whether a better parse of the text improves citation extraction, resolution and recall. 31,432 of 38,415 Judgments (82%) are scans, and almost every Judgment before 2010 is one. Their text is the publisher's OCR layer, which is poor in the older decades ("Si11g", "Enginee1ing", "t!ie"). The poor text breaks citation extraction, the leak checks, BM25 and the sentence splitter. And PRD G7 asks for search that works on a CPU-only machine for the published MCP server.

Four facts make the work hard:
- **No human labels.** No person says which Judgments are relevant to a query. The test cases must come from the corpus itself (PRD §5).
- **Leaks.** A case name, a Supra mention or a Short name left in a query gives the answer away. BM25 then finds the case by its name, and the score means nothing (PRD §11 "Masking").
- **Future law.** The search must see only Judgments decided before the Citing Judgment (G2).
- **Text coverage.** Only the tars for Reporter years 2015–2026 are on disk. The corpus has text for 8,998 of 38,397 Judgments, all decided from 2015 on. Of 92,615 pairs of (numbered paragraph, earlier Cited Judgment), only 19,490 (21%) point to a Judgment with text. Results by decade are impossible on this text.

## Solution

The work has seven parts. Each is a command, and each writes a report where one is needed.

1. **Full-corpus text.** Download and extract the tars for all Reporter years (1950–2026) with the existing `ingest`, `extract-text`, `clean-text` and `cite` commands. Long commands stop cleanly when free disk falls below 100 GB. The run report records the app's disk use by item. All tars are kept.
2. **Masked retrieval evaluation set.** `legal-agent mask` makes one Masked case for each numbered Pinpoint paragraph that cites an earlier Judgment with text. It replaces every Citation span with `[CITATION]`, drops leaking or short cases, and saves the rest with their Gold sets.
3. **Chunks and indexes.** `legal-agent chunk` turns each Judgment into chunks (paragraphs, and the headnote) in Postgres, with statute-section keys. A BM25 index (ParadeDB `pg_search`) covers the chunk text. `legal-agent embed` adds `bge-m3` vectors as `halfvec(1024)` in a separate `chunk_vectors` table, with an HNSW index.
4. **Search.** One `search_judgments` function in the published package runs three channels at the same time:
   - BM25;
   - dense;
   - exact-match (citation strings and statute-section keys).

   It fuses them with RRF, ranks Judgments by their best chunk, optionally adds graph neighbours, and reranks the top 50 with `bge-reranker-v2-m3`. Every channel uses the strict date filter.
5. **Retrieval comparison.** `legal-agent retrieval-eval` runs each configuration over the Masked cases and writes `reports/retrieval-<snapshot_id[:12]>.md`.
6. **Parsing comparison.** `legal-agent parsing-eval` parses a fixed sample of 200 Judgments, mostly scans, in up to three Docling ways: with the PDF's text layer, with a fresh OCR of every page, and optionally with a vision model. It compares text quality, citation extraction, resolution and BM25 recall@50 against the existing text, records the time per page, and writes `reports/parsing-<snapshot_id[:12]>.md`. Its result decides whether the full-corpus run (ticket 19) uses the existing text or new text.
7. **One database image.** Postgres moves from `pgvector/pgvector:pg17` to a pinned ParadeDB `-pg17` image, which carries both pgvector and `pg_search`.

## User Stories

### Full-corpus text

1. As an evaluator, I want the text of every Reporter year extracted, so that the Masked cases, the results by decade and the parsing sample cover the whole corpus.
2. As an evaluator, I want `cite` run again after the extraction, so that Citations to older Judgments resolve against their new text.
3. As the owner, I want `ingest`, `extract-text` and `embed` to stop cleanly, after the current tar or batch, when free disk falls below 100 GB, so that the shared disk never fills.
4. As the owner, I want the run report to record the app's disk use by item (tars, raw text, cleaned text, and each large Postgres table and index), so that I can later decide whether to delete the tars.

### Masked cases: selection

5. As an evaluator, I want one Masked case for each numbered Pinpoint paragraph that cites at least one usable Judgment, so that each passage counts once. In a Judgment with no numbered paragraphs, I want one Masked case for each body chunk window (story 24) that cites at least one usable Judgment. Otherwise the decades before the 1990s have almost no cases (changed after verification 1, 2026-12-09). Only windows that start after the line where the judgment proper starts (for example "The Judgment of the Court was delivered by") give cases. The windows before it hold the editor's headnote, the "referred to" lists and the counsel, as in story 10. A Judgment with no such line keeps all its windows (changed after verification 1b, 2026-12-09).
6. As an evaluator, I want the Gold set of a case to hold every distinct Judgment that a Resolved Citation in the paragraph points to, if that Judgment has text and an earlier Decision date. Then a paragraph that cites three cases has three correct answers, not one correct answer and two wrong ones.
7. As an evaluator, I want `as_of_date` to be the Citing Judgment's Decision date, and every search to see only Judgments decided strictly before it (`decision_date < as_of_date`). Then neither the Citing Judgment nor a later Judgment can be a result.
8. As an evaluator, I want a Cited Judgment decided on or after the Citing Judgment's Decision date left out of the Gold set and counted as `cited_not_earlier`. A Judgment cannot cite a later one, so such a link is a Resolution error.
9. As an evaluator, I want a case whose Citing Judgment or Gold Judgment has no Decision date left out and counted as `no_date`.
10. As an evaluator, I want Citations before the first numbered paragraph left out (Citations in Judgments with no numbered paragraphs are used, story 5). On the 12 Nov run, 153,910 of 304,138 Resolved Citations have no paragraph number. 153,072 of them are before the first numbered paragraph, mostly in the headnote and `Case Law Reference` lists, which the editor writes, not the court. The other 838 are in the unnumbered block of the 67 Judgments with no numbered paragraphs. The report states both counts.
11. As an evaluator, I want Resolved Citations to Judgments without text counted by the decade of the Cited Judgment.

### Masked cases: masking

12. As an evaluator, I want the query to be the whole numbered paragraph. In a Judgment with no numbered paragraphs, the query is the body chunk window that holds the Citation, so the query and the index use the same windows.
13. As an evaluator, I want every Citation span in the paragraph replaced by `[CITATION]`, whatever its Citation category and whether or not it is Resolved. This includes strings, case names, Supra mentions and Short names. In a window case, a span that starts in the window before and ends in this window is masked too (changed after verification 1b).
14. As an evaluator, I want markers joined only by spaces or punctuation (`:`, `=`, `;`, `,`, `and`) merged into one `[CITATION]`, so that a Parallel citation or a list of cases does not become a long row of markers.
15. As an evaluator, I want a case dropped as `leak_name` if a Gold Judgment's party name (petitioner or respondent from metadata, normalised with `norm_party`) is still in the query, or if any *distinctive word* of that name is. A distinctive word has at least 4 letters, is not in a Generic party (`is_generic`), and is in few chunks (low document frequency). Verification 1 found partial names such as "Burmah [CITATION]" and spelling variants that the whole-name check missed. A case is also dropped when a Gold party word of at least 4 letters, not Generic, and in a larger number of chunks is within 6 words of a `[CITATION]` marker, for example "[CITATION], Salem" (changed after verification 1b). These rules do not catch every leak: a read of 20 kept cases that still hold a Gold party word found 6 real leaks (whole names of common words, "Patel Gordhandas' case", place words, OCR-glued tokens). So `retrieval-eval` flags a case as *may leak* when its query still holds any Gold party word with at least 4 letters, not in a Generic party, matched as a whole word in any case. The flag is computed when the evaluation runs; `mask` does not change. Every report gives each metric on all cases and on the cases without the flag, and says whether the order of the configurations is the same on both. The leaks help BM25 and exact-match more than dense search, so a changed order means the leaks change the result (changed after verification 1b review, 2026-12-09).
16. As an evaluator, I want a case dropped as `leak_citation` if a Gold Judgment's metadata citation string is still in the query.
17. As an evaluator, I want a case with fewer than 25 words after masking dropped as `too_short`. Such paragraphs are mostly lists of cases.
18. As an evaluator, I want the pinpoint text after a citation string (`para 1159, per Sikri CJ`) kept. It names a paragraph and a judge, not the case. The report gives the number of cases that contain it.

### Masked cases: storage and report

19. As an evaluator, I want each case to have a stable `case_id`: the hash of its Citing Judgment `path`, Opinion and paragraph number, or, for a body chunk window, of `path`, Opinion and the window's start offset. Then a rerun gives the same ids.
20. As an evaluator, I want each case to store:
    - its query and Gold set;
    - its Citing Judgment, Opinion and paragraph number;
    - `as_of_date`;
    - the Text quality of the Citing Judgment;
    - the Snapshot and the masker version.
21. As an evaluator, I want `mask` to delete all cases and insert the Snapshot's cases again in one transaction, so that a rerun gives the same result. It deletes all of them because `case_id` is stable across Snapshots, so a case from an older Snapshot has the same primary key.
22. As an evaluator, I want `reports/masked-<snapshot_id[:12]>.md` to give:
    - the number of cases and Gold Judgments;
    - the Gold set sizes (1, 2, 3, 4 or more);
    - the dropped cases by reason;
    - the cases by decade and by Text quality of the Citing Judgment;
    - the Gold Judgments by decade and by resolution method;
    - the counts in stories 10 and 11;
    - the query length in words (median, 95th percentile);
    - 5 sample cases chosen by stable hash, each with its query and the titles of its Gold Judgments.

    The report holds no timestamps, so two runs on one Snapshot give the same file.

### Chunks and indexes

23. As a searcher, I want one chunk for each numbered Pinpoint paragraph, so that a result points to a paragraph that the agent can cite.
24. As a searcher, I want a paragraph over 400 words split at sentence boundaries into chunks of at most 400 words. Every part keeps its paragraph number. The same windows split the headnote and the whole text of a Judgment with no numbered paragraphs (paragraph NULL). Half the corpus (19,051 Judgments) has no numbered paragraphs, with a median of about 3,400 words (changed after verification 1).
25. As a searcher, I want the text before the first numbered paragraph (the headnote, where present) stored as chunks with section `headnote`. All other chunks have section `body`.
26. As a searcher, I want each chunk to store the statute-section keys it mentions, so that the exact-match channel can find "Section 438 CrPC" however it is written.
27. As a searcher, I want BM25 on the chunk text through ParadeDB `pg_search`, so that keyword search is true BM25 (with IDF), works with the date filter in one SQL query, and needs no model.
28. As a searcher, I want `bge-m3` dense vectors stored as `halfvec(1024)` in a separate `chunk_vectors` table, so `embed` never writes to `chunks` or its BM25 index. On 2026-12-07, a test on 200 masked queries and 15,000 paragraphs gave the same recall@50, nDCG@10 and MRR with 16-bit and 32-bit vectors, with 99.97% top-50 overlap.
29. As the owner, I want `embed` to be resumable. It embeds newest Judgments first, commits after each batch, and skips chunks that already have a vector for the current model and chunker version.
30. As the owner, I want `embed` to use free GPU memory when at least 3 GB is free, and the CPU otherwise. It uses batches of 8 at 512 tokens. On a GPU out-of-memory error, it halves the batch, and if that fails it continues on CPU. On CPU it runs at low priority (`nice`) on 16 threads.
31. As the owner, I want `embed` to check, before its first run on a device, that 100 chunks embedded on CPU and on GPU differ in cosine score by less than 0.001.

### Search

32. As a searcher, I want BM25 to use every query term after stop words are removed. If p95 latency on the Masked cases is over 1 second, BM25 keeps only the 32 terms with the highest IDF, and the report says so.
33. As a searcher, I want dense search to use HNSW (m 16, ef_construction 64, ef_search 100) with `hnsw.iterative_scan = relaxed_order`, so that the strict date filter still returns 50 results for old `as_of_date`s.
34. As a searcher, I want the exact-match channel to find citation strings in the query with the existing extractor and resolver, and to rank the resolved Judgment first.
35. As a searcher, I want the exact-match channel to turn statute-section mentions in the query into keys (`crpc-1973:438`), and to return the chunks that store the same key.
    - The Act list comes from the titles of the Annotated Central Acts dataset (PRD §6), plus a short list of common abbreviations (CrPC, IPC, CPC, BNS, BNSS, and "Article" for the Constitution).
    - A mention with no Act name ("section 438 of the Code") takes the Act named last before it in the same text. If no Act was named, the mention is skipped.
36. As a searcher, I want the three channels to run at the same time (plain async code) and their rankings fused with RRF, k = 60.
37. As a searcher, I want a Judgment's rank to come from its best chunk, so that the metrics count Judgments, not paragraphs.
38. As a searcher, I want the reranker to get the top 50 Judgments, with at most 3 chunks each, at most 512 tokens for each (query, chunk) pair. The best chunk score ranks the Judgment.
39. As a searcher, I want graph expansion to take the top 10 Judgments after fusion and add the Judgments linked to them in the citation graph, in both directions (cited by them, and citing them). Every added Judgment must be decided strictly before `as_of_date`. Each one is scored by how many of the top 10 link to it. The best 20 join the pool of 50 before the reranker.
40. As a user of the published MCP server, I want `search_judgments` to offer BM25-only search, which needs no model, and hybrid search, which needs the models (PRD §7, G7).

### Retrieval comparison

41. As an evaluator, I want the configurations BM25, dense and hybrid run on all Masked cases.
42. As an evaluator, I want "hybrid", "hybrid plus reranker" and "plus graph expansion" also run on one stable-hash sample of 2,000 Masked cases, so that the reranking gain and the expansion gain compare the same cases.
43. As an evaluator, I want every configuration in one comparison to search the same set of Judgments: those whose chunks all have vectors. The report states that set (Judgment count and Decision-date range). Masked cases with a Gold Judgment outside the set are left out and counted. The restriction is applied inside every channel (BM25, dense, exact-match, graph expansion), not by removing results afterwards, so no channel fills its list with Judgments that are then removed (changed after verification 1).
44. As an evaluator, I want recall@50, nDCG@10 and MRR for each configuration:
    - recall@50 is the share of the Gold set in the top 50;
    - MRR uses the rank of the first Gold Judgment;
    - nDCG@10 uses binary relevance.

    Each value has a 95% bootstrap confidence interval (1,000 resamples over cases, fixed seed). Each gain (reranker, expansion) has a paired bootstrap interval.
45. As an evaluator, I want the results grouped by decade of the Citing Judgment, with every decade shown and a headline number for Citing Judgments from 1990 on (PRD §10). A second table gives recall@50 by decade of the Gold Judgment.
46. As an evaluator, I want one run with exact (not HNSW) dense search on the 2,000-case sample, so that the report gives the HNSW recall against exact search.
47. As an evaluator, I want the latency of "hybrid plus reranker" and "plus graph expansion" measured on 200 cases from the sample, one at a time, after 10 warm-up cases. The report gives p50 and p95 per query for each stage (BM25, dense, exact-match, fusion, expansion, reranking), with the device, CPU model, thread count and system load.
48. As an evaluator, I want the report to give the share of queries with at least one statute-section key, and to state that the citation-string part of the exact-match channel has no effect on Masked cases.
49. As the owner, I want the retrieval report to record the app's disk use by item, like the run report.
50. As an evaluator, I want the report to hold no timestamps, except in the latency section, which is marked as machine-dependent.

### Parsing comparison

51. As an evaluator, I want a sample of 200 Citing Judgments that have Masked cases, stratified by decade and Text quality, chosen by stable hash, and stored as a fixed list in the repo. At least 150 are `ocr` (changed on 2026-12-09: scans are where a better parse can help).
52. As an evaluator, I want each sample Judgment's PDF read from its tar and parsed, one Judgment at a time, in these ways (changed on 2026-12-09):
    - **Docling, text layer:** the PDF's existing text layer with Docling's layout, OCR only on image areas with no text (Docling's default). This measures layout alone.
    - **Docling, fresh OCR:** `force_full_page_ocr=True` with Tesseract (installed: 4.1.1), on CPU. This measures better OCR.
    - **Docling, vision model:** Granite Docling V2 500M, on the GPU if it fits in the free GPU memory, otherwise on the CPU. It runs on a fixed subset of 40 scanned Judgments from the sample, after the other parses, because on the CPU it is slow and a full re-OCR with it would need a GPU anyway; the subset only shows whether it is worth GPU time. The 2B model is an extra row, only on the GPU when it fits. Never stop or move another GPU job. The report records the device, or that the 2B was skipped.

    Docling's settings and version are recorded in the report. The parse time per Judgment and per page is recorded for each way.
53. As an evaluator, I want, for each parse (existing text and each Docling way): a text-quality measure, Citation extraction, Resolution, masking, and BM25 search against the same main index. The text-quality measure is the share of word tokens (3+ letters) not in a fixed English and legal word list stored in the repo; it needs no model. Hybrid search is left out: the sample is mostly older Judgments, and their chunks have no vectors until the full `embed` run, which waits for this result. Only the query side changes, and the report states that limit: a better parse of the indexed Judgments would also help, so the gain is a lower bound.
54. As an evaluator, I want `reports/parsing-<snapshot_id[:12]>.md` to give, for each parse:
    - the text-quality measure;
    - the Citation extraction count;
    - the Resolution rate;
    - the number of Masked cases;
    - BM25 recall@50 with its confidence interval.

    These are given overall, by decade and by Text quality, with the time per page and the projected time for all 31,432 scans on this machine's CPU. The report ends with a recommendation, with the numbers behind it: keep the existing text, re-OCR only a slice (for example the decades before 1990), or re-OCR every scan. A re-OCR becomes a pipeline step before cleaning, after which `chunk`, `mask` and `embed` run again on the new text (changed on 2026-12-09).

## Implementation Decisions

- **Code homes.**
  - **Published package**, `indian_sc_judgments_mcp/search/`:
    - chunking and section keys;
    - BM25, dense, exact-match, fusion, graph expansion, reranking;
    - `search_judgments`.

    The published server needs this code (G7). ADR-0001 already puts a feature's SQL with its logic in the package.
  - **App:**
    - masking (`eval/masking.py`);
    - metrics (`eval/metrics.py`);
    - the comparison runners (`eval/retrieval_eval.py`, `eval/parsing_eval.py`);
    - the Docling step (`parsing/docling_reparse.py`);
    - the CLI commands.
  - **Deleted:** the app's stubs in `src/legal_agent/retrieval/`. The package is the one copy of the search code.
- **Database image.** Move `docker-compose.yml` and the test container to a pinned ParadeDB `-pg17` tag (`latest` is pg18), with both `pg_search` and pgvector. AGPL-3.0 covers the database server, not the MIT package that connects to it. The first ticket proves three things on this machine, before any other search work:
  - `halfvec` with HNSW;
  - a `pg_search` index;
  - a BM25 query with a date filter.

  The ParadeDB image is built on Debian trixie, and the current image is not. So after the switch, check the collation version warning and run `REINDEX DATABASE` if Postgres asks for it. Amend ADR-0001 for the image name and for chunk text in Postgres (next decision).
- **Chunk text in Postgres.** The `chunks` table stores the text, because the BM25 index needs it. This is an exception to ADR-0001's rule that corpus text stays in files. Offsets into the cleaned text stay too, so a pinpoint can be traced to the file.
- **Migrations.**
  - `0013_masked_cases.sql`: `masked_cases(case_id pk, citing_path, opinion, paragraph, as_of_date not null, query not null, gold text[] not null with at least one element, text_quality, snapshot_id, masker_version)`. Dropped cases are not stored. The run counts them.
  - `0014_chunks.sql`:
    - `chunks(chunk_id pk, path, opinion, ordinal, paragraph, section, char_start, char_end, text, decision_date, section_keys text[], chunker_version, snapshot_id)`;
    - `chunk_vectors(chunk_id pk references chunks, embedding halfvec(1024) not null, embed_model, chunker_version)`, so `embed` never writes to `chunks` or its BM25 index;
    - the `pg_search` BM25 index on `text`;
    - a GIN index on `section_keys`;
    - a btree index on `decision_date`.
  - The HNSW index on `chunk_vectors.embedding` is created by the migration and kept up to date by inserts. `embed` also ensures it at the end of a run.
- **Commands.**
  - `legal-agent run` adds `mask` and `chunk` after `cite`.
  - `embed`, `retrieval-eval` and `parsing-eval` are separate commands, because they run for hours.
  - The full-corpus extraction is `ingest --tar-years 1950-2026` followed by `run --tar-years 1950-2026`. `run` reuses the Snapshot when the listing is unchanged.
- **Pure cores, no database.**
  - The masker: paragraph text, spans and Gold names and strings in, query or drop reason out.
  - The chunker: cleaned text and paragraph offsets in, chunks out.
  - The section-key extractor: text and Act list in, keys out.
  - The metrics: rankings and Gold sets in, numbers out.
  - RRF.

  Reuse `norm_party`, `is_generic` and the citation extractor. Do not write new name rules.
- **Gold set, not a single answer.** PRD §5 says "treat the cited judgment as relevant". This spec uses all the earlier Resolved Cited Judgments of the paragraph, so each query is used once.
- **Strictly before.** Every channel, and graph expansion, filters `decision_date < as_of_date`. The graph queries elsewhere use "on or before" for Citing Judgments. That is right for them, but here it would let the Citing Judgment find itself.
- **Marker.** `[CITATION]` stays in the stored query. It is the same in every query, so it does not favour one Judgment. It keeps the text readable for the later step that turns passages into questions with an LLM.
- **GPU use.** `embed` uses free GPU memory next to other users. The owner accepted the risk: a vLLM server elsewhere on the machine that restarts while `embed` holds about 2 GB can fail to start. `embed` never starts, stops or reconfigures another process. Reranking and query embedding in `retrieval-eval` use the same device rule as `embed`.
- **Fusion without tuning.** RRF needs no weights. A 2025 study of French legal retrieval found that untuned fusion can score below the best single method (Louis et al., COLING 2025). So BM25 alone and dense alone always appear beside hybrid. If hybrid loses, the report says so.
- **Annotated Central Acts.** Only the Act titles are used, to build section keys. The statutes text and the statutes server are not part of this spec. Store the derived Act list (title, short forms, key) as a committed file, with the dataset's record id.

- **Shared server disk.** The server's `/` disk is a slow spinning disk that everyone shares (AGENTS.md). Every big job (re-embed, re-index, index build, full-corpus run, re-OCR, model download) starts only after `cat /proc/pressure/io` shows `avg10` at or below ~20 and after the owner has posted it to the team. Long jobs run off-hours where possible, log at INFO or WARN, back off on retries, and remove their temporary files (added on 2026-12-10).

## Testing Decisions

- **Good tests check behaviour at a seam.** A test gives text, spans or a fixture corpus, and checks the result: the query, the drop reason, the chunks, the ranking, the stored rows or the report. It does not check private helpers or SQL text.
- **Pure seams, unit tests.**
  - Masker:
    - one string Citation; a Parallel citation (one marker); a list of three cases (one marker);
    - a case name, a Supra mention, a Short name;
    - `leak_name`, and a Generic party left in the text (not a leak);
    - `leak_citation`; `too_short`; pinpoint text kept.
  - The PRD §11 property, with `hypothesis`: no kept query holds a Gold party name (other than Generic parties) or a Gold citation string.
  - Chunker:
    - one chunk per paragraph;
    - a 1,000-word paragraph split at sentence boundaries, every part with its paragraph number;
    - the headnote chunk;
    - offsets that give back the text.
  - Section keys: the four ways of writing Section 438 CrPC give one key; "of the Code" takes the last Act named; with no Act named, no key.
  - Metrics: hand-computed recall@50, nDCG@10 and MRR for Gold sets of 1 and 3. RRF on two small rankings.
- **Postgres seam, integration tests** on the fixture corpus in a ParadeDB test container:
  - `cite`, then `mask`: a paragraph with two Gold Judgments gives one case with both; a Cited Judgment without text is left out; a same-day Cited Judgment is counted as `cited_not_earlier`; the unnumbered block gives no case; a rerun gives the same ids, queries and report.
  - `chunk`: BM25 finds a chunk by a rare word, and the date filter removes a later Judgment.
  - Dense search with HNSW and iterative scan returns 50 results under a strict date filter. These tests use small fixed vectors, not the model.
  - `search_judgments` with fake channel results: fusion, best-chunk ranking, the 3-chunk limit, and graph expansion that never adds a later Judgment.
  - The disk guard: with free space set below the limit, `embed` stops after the current batch with a clear message.
- **No live bucket, network, model or GPU** in tests. Model calls sit behind an interface that the tests replace.
- **Tests come first** (TDD) for each ticket.

## Out of Scope

- Deleting tars, and the checks for it. The owner decides after reading the disk-use numbers.
- The fixed CI regression set (about 200 cases and a corpus slice). It is picked later from `masked_cases` by stable hash.
- A development/test split. `as_of_date` is stored, so a later split by date is one query.
- Multi-issue questions. They are built later from Masked cases of one Citing Judgment.
- Turning queries into natural questions with an LLM.
- A second reranker (PRD §15, optional).
- `bge-m3` sparse (learned keyword) output.
- The re-OCR of the whole corpus or a slice. Ticket 18's result (story 54) was +0.018 BM25 recall@50 with overlapping intervals, at 19.4 days of CPU; the owner decided on 2026-12-10 to keep the existing text.
- The statutes server and statute text.
- High Court and foreign Citations as Gold. Only Supreme Court Judgments are in the corpus.

## Further Notes

- The PRD says the scores are pessimistic. A Judgment that the paragraph does not cite can also be relevant, and it counts as wrong. Use the results to compare configurations, not as an absolute quality.
- Gold Judgments resolved by `name`, `short_name` or `supra` are less exact than `string` ones. The masked report gives the Gold Judgments by method, so the retrieval report can give results without the less exact methods if they differ.
- The `halfvec` test of 2026-12-07 had too many Gold paragraphs in its pool (14,248 of 15,000), so its absolute scores mean nothing. It only shows that the 16-bit rounding does not change the ranking. Script: kept in the session scratchpad, not in the repo.
- Measured `bge-m3` speed on CPU, with other sessions loading the machine: about 4.5 texts a second. That is about 17 hours for the 2015-on text (about 281,000 chunks) and about 3 days for the full corpus (about 1.2 million chunks, estimated). The GPU is much faster when it has free memory.
- Measured disk use on 2026-12-07: 3.8 GB of tars, 1.0 GB of text and a 630 MB database. Estimated after the full corpus: about 37 GB, with 243 GB free on the shared disk.
- The numbers from the 12 Nov run (Snapshot `0679ec43c648`) are replaced by the full-corpus run.
- New terms for GLOSSARY.md, when they are built: *Chunk*, *Section key*, *Configuration* (one search setup in the comparison).
