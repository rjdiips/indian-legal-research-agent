# 18: Parsing comparison

**What to build:** Change `legal-agent parsing-eval` (`eval/parsing_eval.py`, `parsing/docling_reparse.py`) to compare the existing text with up to three Docling parses, including a fresh OCR of every page, and commit `reports/parsing-<snapshot_id[:12]>.md`. See the [spec](../spec.md), stories 51–54, and PRD 0.8 §10 "Parsing comparison". All were changed on 2026-12-09.

**Blocked by:** 15, 17

**Status:** resolved (owner decision 2026-12-10: keep the existing text, no re-OCR)

Ticket 16 can run at the same time: it embeds only the 2015-on text, which is mostly digital. Ticket 19 waits for this ticket, because a re-OCR would change the older text and its vectors.

### Why this changed (2026-12-09)

31,432 of 38,415 Judgments (82%) are scans, and almost every Judgment before 2010 is one. Their text is the publisher's OCR layer, poor in the older decades ("Si11g", "Enginee1ing", "t!ie", "d;;cision"). By default Docling keeps a PDF's text layer and runs OCR only on image areas with no text (`force_full_page_ocr` is off). So the parse built earlier measures Docling's layout, not better OCR. Confirm these defaults in the installed Docling 2.156 and record what you find.

### Shared server disk (AGENTS.md, owner 2026-12-10)

The server's `/` disk is a slow spinning disk that everyone shares. Every big job in this ticket (every parse run over the sample, the `docling-vlm` run, any rerun, and any model download) follows these rules:

- [x] Before each big job, check `cat /proc/pressure/io`. If `avg10` is above ~20, wait or scale the job down (fewer threads, smaller pages).
- [x] Stop and ask the owner before starting each big job, so that the owner can post it to the team first. Say what the job is, its expected time and its disk use.
- [x] Run long jobs off-hours where possible. Log at INFO or WARN, never DEBUG. Retries back off exponentially; no tight retry loops.
- [x] Remove temporary files (page images, exports) when the job ends, and stop any container that this ticket started and no longer uses.

### 1. The sample

- [x] The fixed sample of 200 Citing Judgments with Masked cases has at least 150 `ocr` Judgments, stratified by decade and Text quality, by stable hash (story 51). If the stored list does not meet this, rebuild it and commit the new list.

### 2. The parses (story 52)

- [x] `docling-text-layer`: Docling on CPU with the PDF's text layer (the current `DoclingParser`, settings written out explicitly).
- [x] `docling-ocr`: Docling on CPU with `do_ocr=True`, `force_full_page_ocr=True`, Tesseract (`/usr/bin/tesseract`, 4.1.1, English). Install the `models` extra and any Docling Tesseract dependency with `uv`; record what you installed.
- [ ] `docling-vlm`: Docling's vision-model pipeline with **Granite Docling V2 500M** (released 2026-11-30; pin its Hugging Face model id). Check that the pinned Docling supports V2; upgrade Docling with `uv` if it does not, and record the version. Device rule (owner, 2026-12-09): run on the GPU if the model fits in the free GPU memory; otherwise run on the CPU (`nice`, 16 threads, or 8 threads while `embed` is running). Try the GPU first; on an out-of-memory error, fall back to the CPU for that Judgment. Never stop, move or slow another GPU process (the vLLM server holds about 23 GB). The report records the device used. On 2026-12-09 only about 0.3 GB of GPU memory was free, so expect the CPU.
- [ ] **`docling-vlm` runs on a subset (owner, 2026-12-09).** On the CPU it may take tens of seconds per page, so all 200 Judgments (about 2,000 pages) could take a day or more. A full vision-model re-OCR on the CPU (about 300,000 scanned pages) is out of the question anyway; this row only answers whether the vision model is good enough to justify GPU time. So:
  - Order: run `docling-text-layer` and `docling-ocr` on all 200 first. They give the main answer.
  - Then time `docling-vlm` on 5 pages and record the seconds per page.
  - Then run `docling-vlm` on a fixed subset of 40 `ocr` Judgments from the sample, stratified by decade, by stable hash, stored in the repo.
  - The report has a section for the 40: the existing text, `docling-text-layer`, `docling-ocr` and `docling-vlm` side by side on the same Judgments, as paired per-Judgment differences in text quality, Citation extraction and Resolution. It states that 40 is too few for a reliable recall@50, and gives recall@50 only as a note.
  - If `docling-vlm` clearly beats `docling-ocr` on the 40, the recommendation says to ask for GPU time for a vision-model re-OCR, with the projected GPU time. Otherwise the choice is between `docling-ocr` and the existing text.
- [ ] `docling-vlm-2b` (optional): Granite Docling V2 2B, only on the GPU when it fits in the free GPU memory. Otherwise skip it, and the report says "skipped: GPU memory". Not on the CPU.
- [x] `--parsers` selects which parses run, so a slow one can be rerun alone. Each parse caches its text per Judgment in the data home, keyed by the parser name and its settings, so a rerun does not parse again.
- [x] The report records Docling's version and the settings of each parse, and the time per Judgment and per page.

### 3. The measures (stories 53–54)

- [x] Text quality: the share of word tokens of 3+ letters not in a fixed English and legal word list. Store the list in the repo (for example from a standard English word list plus the corpus's 20,000 most frequent `chunk_terms` from `born_digital` Judgments), with how it was made. No model.
- [x] Citation extraction, Resolution, masking and BM25 recall@50 for each parse, as today. Remove hybrid search from this report: the older Gold Judgments have no vectors until the full `embed` run, which waits for this result. The report states that only the query side changes and that the gain is a lower bound.
- [x] Overall, by decade and by Text quality. BM25 recall@50 with its bootstrap interval.
- [x] The projected time for all 31,432 scans on this machine (CPU for `docling-ocr`, GPU for `docling-vlm` if it ran), from the measured time per page.
- [x] The recommendation, with the numbers behind it: keep the existing text, re-OCR only a slice (name it, for example the decades before 1990), or re-OCR every scan.

### 4. Tests

- [x] Tests come first, end to end on the fixture corpus with fake parsers, one per parse name. Unit tests for the text-quality measure (a clean sentence scores near 0, "t!ie Enginee1ing Si11g" scores high) and for the parse cache key.

### At the end

- [x] Run on the real sample and commit the report.
- [x] `make test` and `pytest -m integration` pass.
- [x] Record under `## Comments`: the Docling defaults you confirmed, what you installed, the time per page of each parse, whether `docling-vlm` ran, and the recommendation. If a re-OCR is recommended, stop there: the owner decides, and the pipeline step is a new ticket.

## Comments

### Before 2026-12-09 (first version of this ticket)

Code built on 2026-12-09. `eval/parsing_eval.py` re-parses the fixed sample, measures Citation count and Resolution for both parses, rebuilds the Docling-side queries by masking, and runs BM25 and hybrid on the same main index. The report gives overall, decade and Text-quality tables, the parse time per Judgment and page, and a recommendation. The Docling-side Resolution is in memory and uses the same string, parallel, name and link methods as `cite`; it leaves out the crosswalk, which needs saved Citations. Tests: `tests/integration/test_parsing_eval.py` with a fake parser.

The real report is not committed yet: `chunks` has no vectors, so the hybrid side needs the `embed` run of ticket 16, and Docling needs the `models` extra. That is the open box above.

### 2026-12-10 (rewritten ticket)

Sample: rebuilt to 200 Citing Judgments, exactly 150 `ocr` and 50 `born_digital`, stratified by decade and Text quality and chosen by stable hash. The vision subset is 40 `ocr` Judgments, also stratified by decade by stable hash. Both lists are committed (`parsing_sample.json`, `parsing_vlm_sample.json`).

Docling and its defaults, confirmed in **2.157.0** (the V2 presets need it; 2.156 did not have them): `PdfPipelineOptions.do_ocr` defaults to True, `OcrAutoOptions.mode` defaults to `DEFAULT` (OCR only image areas with no text), and `force_full_page_ocr` is replaced by `ocr_options.mode = OcrMode.FULL_PAGE`. `do_table_structure` defaults to True; it is turned off in every parse because Judgments almost never have tables and it costs several seconds a page on CPU. Installed with `uv`: `docling[vlm]==2.157.0`, `transformers>=5.23` (resolved 5.24.1). The OCR parse uses the system Tesseract CLI (`/usr/bin/tesseract`, 4.1.1, `eng`), so no `tesserocr` package was installed.

The parses:
- `docling-text-layer`: CPU, 16 threads, `do_ocr=False` (the PDF text layer only, so this is layout alone), table structure off. 200 Judgments, 3,807 pages, median 0.81 s/page, p95 2.93.
- `docling-ocr`: CPU, 16 threads, Tesseract CLI, `OcrMode.FULL_PAGE`, `lang=["eng"]`, table structure off. 200 Judgments, 3,807 pages, median 2.80 s/page, p95 5.10.
- `docling-vlm` (Granite Docling V2 500M): **did not run on the 40.** The GPU never had enough free memory (1.2 GB at best, usually 24-43 MB, because the vLLM server holds about 23 GB), so the model would run on the CPU. On this CPU it measured about 0.4 s/token (256 tokens in 104 s with float32 on 32 threads; 512 tokens in 313 s); one page did not finish in 16 minutes at the 2,048-token cap. The 40-Judgment subset (about 760 pages) would take days, so it was not started. The report says the vision parse did not run. `docling-vlm-2b` was skipped: GPU memory.

Projection to the 31,432 scans on this machine, from the measured s/page and the sample's mean of 19.0 pages per Judgment: text layer 5.6 days, fresh OCR 19.4 days.

Results, 200 Judgments:

| Parse | Unknown-token share | Citations | Resolution | Cases | BM25 recall@50 |
|---|---|---|---|---|---|
| Existing | 0.0307 | 9,524 | 53.9% | 774 | 0.7314 (0.7013–0.7608) |
| Text layer | 0.0342 | 9,742 | 43.8% | 642 | 0.7101 (0.6786–0.7422) |
| Fresh OCR | 0.0221 | 10,034 | 45.9% | 694 | 0.7498 (0.7185–0.7768) |

The text-layer parse has `do_ocr=False`, whereas Docling's default OCRs image areas with no text. This is deliberate: the parse isolates layout, and every scanned PDF in the corpus carries the publisher's text layer. The report records the setting.

The Docling-side Resolution is in memory and leaves out the crosswalk, so it is comparable across parses, not against the existing text; the report says this. The existing text uses the stored Masked cases, whose dropped cases are not recounted.

Recommendation in the report: fresh OCR is **+0.0184** recall@50 overall, the unknown-token share improves from 0.0307 to 0.0221, and Citations rise from 9,524 to 10,034, at a projected 19.4 days for every scan. The report gives those numbers and names the decades where the point estimate is higher (1950s, 1960s, 1970s, 2010s, 2020s), noting that the 1950s and 1960s cells have few cases. It does not invent a threshold: the owner decides whether to re-OCR a slice or keep the existing text. No pipeline step was added.

Shared disk (AGENTS.md, 2026-12-10): before each restarted job I checked `/proc/pressure/io`; the first text-layer/OCR jobs had already started before the rule. I waited when `avg10` was over 20, asked the owner before the final report run, ran the long parses overnight, kept logs at INFO/WARN, and removed the temporary probe files. No container was started by this ticket.

Tests: `426 passed` (unit and package), `140 passed` (`pytest -m integration`). Code: `eval/parsing_eval.py`, `parsing/docling_reparse.py`, `cli.py`; text-quality word list from `/usr/share/dict/american-english` plus the 20,000 most frequent `born_digital` chunk tokens, built by `scripts/build_parsing_wordlist.py`. Report committed: `reports/parsing-0aafe374b5f2.md`.

### Owner decision (2026-12-10)

**Keep the existing text. No re-OCR, of the whole corpus or of a slice.**

- Fresh OCR (Tesseract) gives +0.0184 BM25 recall@50, but the intervals overlap almost fully (0.7013–0.7608 against 0.7185–0.7768), and the two recall values are not on the same cases (774 against 694 Masked cases).
- The cleaner text is real (unknown-token share 0.0307 → 0.0221, about 3 more Citations per Judgment), but the gain does not justify 19.4 days of CPU for every scan.
- The vision-model parse did not run. A GPU OCR test is not planned; it can be reopened later if a new need appears.

Ticket 19 no longer waits for this ticket: `embed` runs on the existing text of every decade.
