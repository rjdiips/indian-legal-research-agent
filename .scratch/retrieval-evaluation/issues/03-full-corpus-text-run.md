# 03: Full-corpus text run

**What to build:** Nothing new. Run `ingest --tar-years 1950-2026`, then `run`, on the real corpus. See the [spec](../spec.md), stories 1–2.

**Blocked by:** 02

**Status:** resolved

- [x] All Reporter years 1950–2026 are downloaded and extracted. All tars are kept.
- [x] `cite` has run again over the larger corpus, and the Resolution and Treatment reports are committed.
- [x] The run report is committed, with the disk use by item.
- [x] Record under `## Comments` in this file: Judgments with text by decade and by Text quality, the new Resolution rate, and the disk use against the spec's estimate of about 37 GB.

## Comments

Full run on 2026-12-08, Snapshot `0aafe374b5f2` (231 English tars, 1950–2026; 18.7 GB downloaded).

**The ticket command did not reach the older years when the run started.** `run` had no `--tar-years`; it always ingested and extracted the default years (2015–2026) and made a new, smaller Snapshot. So after `ingest --tar-years 1950-2026` I ran the same stages by hand: `extract-text --tar-years 1950-2026`, `clean-text`, `cite`, `mask`, `report`. The reports are named by Snapshot `0aafe374b5f2`. Commit `d24a3c4` adds `run --tar-years`, and the spec now names `run --tar-years 1950-2026`. A rerun would reuse this Snapshot, because the listing is unchanged.

**Text.** 38,410 of 38,415 Judgments have text. Five have no English PDF: `1999_2_834_856`, `1999_2_857_879`, `2023_10_160_288`, `2023_3_30_compressed`, `S_1996_6_631_656`. There are 0 extraction errors and 0 cleaning errors. 515,019 paragraphs were found; 19,359 Judgments have numbered (Pinpoint) paragraphs. 5,180 paths were present in two years' tars; each was extracted once (the later Reporter year's tar wins).

| Decade | Judgments | With text | born_digital | ocr |
|---|---|---|---|---|
| 1950s | 1,004 | 1,004 | 0 | 1,004 |
| 1960s | 3,170 | 3,170 | 35 | 3,135 |
| 1970s | 2,928 | 2,928 | 0 | 2,928 |
| 1980s | 2,700 | 2,700 | 2 | 2,698 |
| 1990s | 6,497 | 6,494 | 3 | 6,491 |
| 2000s | 9,091 | 9,091 | 0 | 9,091 |
| 2010s | 7,931 | 7,931 | 1,847 | 6,084 |
| 2020s | 5,094 | 5,092 | 5,091 | 1 |
| **All** | **38,415** | **38,410** | **6,978** | **31,432** |

The corpus is 81.8% `ocr` and 18.2% `born_digital`. Every decade before the 2010s is almost all OCR.

**Citations.** 1,248,020 Citations, 590,158 Resolved (47.3%). `supreme_court` strings: 368,944 of 451,130 (81.8%). The 2015-on slice was 58.3% and 86.6%; the older decades add high-court, foreign and name/Supra Citations that resolve less often. The all-category rate rises by decade: 1950s 8.3%, 1980s 35.3%, 2000s 41.5%, 2010s 56.7%, 2020s 60.3%. No parse errors. Reports: `reports/citations-0aafe374b5f2.md` and `reports/treatments-0aafe374b5f2.md`.

**Masked cases (for tickets 05 and 06).** 74,776 cases, 118,700 Gold Judgments. Only 13 Cited Judgments still lack text. The 10,148 cases dropped after masking carry 31,435 Gold Judgments. The query side is thin before the 2000s: cases by decade are 1950s 20, 1960s 36, 1970s 136, 1980s 490, 1990s 1,364, 2000s 10,055, 2010s 33,052, 2020s 29,623. The cause is paragraph coverage, not text: only 5.3% of 1950s Judgments and 15.6% of 1990s Judgments have numbered paragraphs. So the retrieval report can give every decade, but the early decades will have small samples.

**Disk.** About 25.3 GB: tars 21.14 GB, raw text 1.29 GB, cleaned text 1.60 GB, database 1.27 GB (`pg_database_size`; the run report lists each table and index over 50 MB). That is about 12 GB under the spec's ~37 GB estimate. 322 GB is free on the shared disk; the estimate assumed 243 GB.

**Bug found by the run and fixed.** `mask` deleted only the new Snapshot's rows. `case_id` is stable across Snapshots, so the aborted 2015–2026 run's rows collided on `masked_cases_pkey`. Commit `138cac3` deletes and rebuilds the whole table in one transaction, with a regression test.

**Code review.** Five findings are fixed: `pg_search` was not preloaded on the existing data directory (`506fec5`); `run` ignored the year range (`d24a3c4`); `no_date` kept the case instead of leaving it out, and the report did not say how many Gold Judgments went with dropped cases (`6f02b5f`); table sizes left out TOAST (`03bfd7d`); and `run` did not check free disk before `cite` and `mask` (`f93802b`). The full corpus then showed that two report queries planned as nested loops over 1.25M Citations and 118k Gold Judgments and took hours; `1b17045` rewrites them to about 40 seconds each with the same counts. The review's short-name leak example is the Citing Judgment, not a Gold Judgment: `2023_12_753_766` is *Sita Soren*, while its Gold `1991_2_741_744` is *Sub-Committee*. The strict date filter excludes the Citing Judgment, so the text does not leak an answer.

