# Parsing comparison: Snapshot `0aafe374b5f2ea9fdaabe9639d735a61feee647b4b978ed90df6e17e078f0686`

Sample: 200 Citing Judgments that have Masked cases, stratified by decade and Text quality, chosen by stable hash. It is the committed fixed list and at least 150 are `ocr`.

The limit: only the query side changes. Every parse searches the same main index, which holds the existing text and its vectors. A Docling parse changes the query and its Gold set, not the index, so a gain measured here is a lower bound.

Resolution on a Docling parse is in memory: it uses the string, parallel, name and link methods but leaves out the crosswalk, which needs saved Citations. Compare it across parses, not against the existing text.

The *unknown-token share* is the share of word tokens of 3+ letters that are not in the fixed English and legal word list. Lower is better. Text quality (the `ocr` or `born_digital` classification) is a separate column. BM25 is the only configuration: the older Gold Judgments have no vectors until the full `embed` run, which waits for this result.

## Docling and its settings

Docling version: 2.157.0. Tesseract: 4.1.1 at `/usr/bin/tesseract`.

| Parse | Model or engine | OCR mode | Device | Threads |
|---|---|---|---|---|
| Docling, text layer | `none (PDF text layer only)` | none | cpu | 16 |
| Docling, fresh OCR (Tesseract) | `tesseract-cli` | full_page | cpu | 16 |

Settings: `Docling, text layer` do_ocr=False, do_table_structure=False, force_full_page_ocr=False, lang=[]; `Docling, fresh OCR (Tesseract)` do_ocr=True, do_table_structure=False, force_full_page_ocr=True, lang=['eng'].

Skipped: `docling-vlm-2b` (skipped: GPU memory).

## Overall

| Parse | Unknown-token share | Citation count | Resolution rate | Masked cases | recall@50 BM25 (95% interval) |
|---|---|---|---|---|---|
| Existing text | 0.0307 | 9524 | 53.9% | 774 | 0.7314 (0.7013–0.7608) |
| Docling, text layer | 0.0342 | 9742 | 43.8% | 642 | 0.7101 (0.6786–0.7422) |
| Docling, fresh OCR (Tesseract) | 0.0221 | 10034 | 45.9% | 694 | 0.7498 (0.7185–0.7768) |

Cases dropped after masking: Docling, text layer {'leak_name': 79, 'leak_citation': 0, 'too_short': 12}; Docling, fresh OCR (Tesseract) {'leak_name': 87, 'leak_citation': 0, 'too_short': 6}. The existing text uses the stored Masked cases; its dropped cases are not recounted here.

## By decade of the Citing Judgment

| Parse | Decade | Judgments | Unknown-token share | Citation count | Resolution rate | Masked cases | recall@50 BM25 (95% interval) |
|---|---|---|---|---|---|---|---|
| Existing text | 1950s | 3 | 0.0461 | 68 | 23.5% | 7 | 0.4286 (0.1429–0.8571) |
| Existing text | 1960s | 12 | 0.0544 | 235 | 26.8% | 21 | 0.8095 (0.6429–0.9524) |
| Existing text | 1970s | 12 | 0.0616 | 248 | 35.1% | 39 | 0.8077 (0.6923–0.9103) |
| Existing text | 1980s | 13 | 0.0427 | 334 | 31.4% | 29 | 0.9569 (0.8793–1.0000) |
| Existing text | 1990s | 24 | 0.0306 | 725 | 44.8% | 61 | 0.9071 (0.8361–0.9672) |
| Existing text | 2000s | 49 | 0.0260 | 1629 | 42.7% | 127 | 0.7980 (0.7245–0.8605) |
| Existing text | 2010s | 49 | 0.0264 | 3075 | 60.6% | 307 | 0.6636 (0.6119–0.7113) |
| Existing text | 2020s | 38 | 0.0196 | 3210 | 61.7% | 183 | 0.6908 (0.6305–0.7547) |
| Docling, text layer | 1950s | 3 | 0.0604 | 79 | 17.7% | 6 | 0.5000 (0.1667–0.8333) |
| Docling, text layer | 1960s | 12 | 0.0656 | 251 | 23.5% | 25 | 0.8900 (0.7700–1.0000) |
| Docling, text layer | 1970s | 12 | 0.0752 | 234 | 32.5% | 33 | 0.7879 (0.6667–0.9091) |
| Docling, text layer | 1980s | 13 | 0.0544 | 334 | 26.6% | 26 | 0.8173 (0.6827–0.9615) |
| Docling, text layer | 1990s | 24 | 0.0356 | 718 | 37.9% | 60 | 0.7861 (0.6861–0.8778) |
| Docling, text layer | 2000s | 49 | 0.0274 | 1611 | 30.2% | 97 | 0.7952 (0.7199–0.8670) |
| Docling, text layer | 2010s | 49 | 0.0270 | 3079 | 46.7% | 221 | 0.6471 (0.5852–0.7074) |
| Docling, text layer | 2020s | 38 | 0.0199 | 3436 | 53.4% | 174 | 0.6670 (0.6002–0.7283) |
| Docling, fresh OCR (Tesseract) | 1950s | 3 | 0.0236 | 107 | 17.8% | 9 | 0.8889 (0.6667–1.0000) |
| Docling, fresh OCR (Tesseract) | 1960s | 12 | 0.0305 | 276 | 25.4% | 19 | 0.8289 (0.6579–0.9737) |
| Docling, fresh OCR (Tesseract) | 1970s | 12 | 0.0331 | 228 | 36.8% | 30 | 0.9167 (0.8167–1.0000) |
| Docling, fresh OCR (Tesseract) | 1980s | 13 | 0.0241 | 317 | 33.4% | 26 | 0.9327 (0.8269–1.0000) |
| Docling, fresh OCR (Tesseract) | 1990s | 24 | 0.0209 | 739 | 44.8% | 73 | 0.8973 (0.8310–0.9567) |
| Docling, fresh OCR (Tesseract) | 2000s | 49 | 0.0204 | 1685 | 35.6% | 113 | 0.7848 (0.7103–0.8483) |
| Docling, fresh OCR (Tesseract) | 2010s | 49 | 0.0211 | 3228 | 48.9% | 267 | 0.6755 (0.6225–0.7268) |
| Docling, fresh OCR (Tesseract) | 2020s | 38 | 0.0196 | 3454 | 52.6% | 157 | 0.7028 (0.6397–0.7642) |

## By Text quality of the Citing Judgment

| Parse | Text quality | Judgments | Unknown-token share | Citation count | Resolution rate | Masked cases | recall@50 BM25 (95% interval) |
|---|---|---|---|---|---|---|---|
| Existing text | born_digital | 50 | 0.0197 | 2797 | 60.9% | 222 | 0.6939 (0.6388–0.7480) |
| Existing text | ocr | 150 | 0.0343 | 6727 | 51.0% | 552 | 0.7464 (0.7131–0.7795) |
| Docling, text layer | born_digital | 50 | 0.0198 | 2972 | 48.8% | 177 | 0.7249 (0.6611–0.7830) |
| Docling, text layer | ocr | 150 | 0.0391 | 6770 | 41.7% | 465 | 0.7044 (0.6655–0.7443) |
| Docling, fresh OCR (Tesseract) | born_digital | 50 | 0.0187 | 2985 | 46.8% | 167 | 0.7416 (0.6791–0.8032) |
| Docling, fresh OCR (Tesseract) | ocr | 150 | 0.0233 | 7049 | 45.5% | 527 | 0.7524 (0.7170–0.7858) |

## Parse time

| Parse | Judgments | Pages | Median s/Judgment | p95 s/Judgment | Median s/page | p95 s/page | Device |
|---|---|---|---|---|---|---|---|
| Docling, text layer | 200 | 3807 | 12.43 | 63.08 | 0.81 | 2.93 | cpu |
| Docling, fresh OCR (Tesseract) | 200 | 3807 | 41.78 | 238.81 | 2.80 | 5.10 | cpu |

Projection to the 31,432 scans on this machine, from the measured s/page and the sample's mean pages per Judgment:

| Parse | Seconds/page | Mean pages per Judgment | Projected time |
|---|---|---|---|
| Docling, text layer | 0.81 | 19.0 | 5.6 days |
| Docling, fresh OCR (Tesseract) | 2.80 | 19.0 | 19.4 days |


## Vision model on the 40-Judgment subset

The subset is 40 `ocr` Judgments from the sample, stratified by decade and chosen by stable hash. It is the committed fixed list. 40 is too few for a reliable recall@50, so recall is a note, not the decision.

| Parse | Judgments | Unknown-token share | Citation count | Resolution rate | Masked cases | recall@50 (note) |
|---|---|---|---|---|---|---|
| Existing text | 40 | 0.0376 | 1939 | 55.7% | 118 | 0.8132 |
| Docling, text layer | 40 | 0.0417 | 2002 | 51.8% | 106 | 0.7525 |
| Docling, fresh OCR (Tesseract) | 40 | 0.0248 | 2067 | 54.5% | 112 | 0.7766 |

### Paired per-Judgment differences

Each value is the mean per-Judgment difference (other minus baseline), with a paired bootstrap 95% interval. A negative unknown-token share difference is better.

| Comparison | Judgments | Unknown-token share | Citation count | Resolution rate |
|---|---|---|---|---|
| Existing text to Docling, text layer | 40 | +0.0041 (+0.0027–+0.0057) | +1.5750 (-0.4750–+5.1250) | -0.1240 (-0.1655–-0.0868) |
| Existing text to Docling, fresh OCR (Tesseract) | 40 | -0.0128 (-0.0180–-0.0087) | +3.2000 (+0.2250–+7.7769) | -0.0765 (-0.1369–-0.0129) |
| Docling, text layer to Docling, fresh OCR (Tesseract) | 40 | -0.0169 (-0.0231–-0.0119) | +1.6250 (+0.2994–+3.2756) | +0.0475 (+0.0029–+0.0958) |

The vision-model parse did not run on this machine: the GPU never had enough free memory (the vLLM server holds about 23 GB), and on the CPU one page did not finish in 16 minutes at the 2,048-token cap, so the 40-Judgment subset would take days.

## Recommendation

Fresh OCR against the existing text on the sample: BM25 recall@50 0.7498 against 0.7314 (+0.0184); unknown-token share +0.0085 (positive means fewer unknown tokens); Citation count 10034 against 9524; Resolution rate 45.9% against 53.9%; projected time for every scan 19.4 days. The text-layer parse (layout alone) gives recall@50 0.7101, so layout is not the main change. A full re-OCR of every scan is a large cost for this gain. The decades where the point estimate is higher are 1950s (9 cases), 1960s (19 cases), 1970s (30 cases), 2010s (267 cases), 2020s (157 cases); the 1950s and 1960s cells have few cases, so read them with their intervals. The owner decides: re-OCR only those decades, or keep the existing text.
