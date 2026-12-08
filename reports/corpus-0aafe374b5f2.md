# Corpus run: Snapshot `0aafe374b5f2ea9fdaabe9639d735a61feee647b4b978ed90df6e17e078f0686`

English tars for Reporter years 1950–2026; metadata for every year. Decades are by Decision date.

## Judgment counts

| | Judgments |
|---|---|
| Judgments | 38415 |
| Duplicate metadata rows dropped | 5181 |
| In those Reporter years | 38415 |
| English PDF found (extraction attempted) | 38410 |
| Raw text extracted | 38410 |
| Extraction errors | 0 |
| Cleaned | 38410 |
| Cleaning errors | 0 |

## Text quality

Share of Judgments whose English PDF was found.

| Text quality | Judgments | Share |
|---|---|---|
| ocr | 31432 | 81.8% |
| born_digital | 6978 | 18.2% |

## Bench size parse rate and paragraph coverage, by decade

Over cleaned Judgments. Paragraph coverage = share with numbered (Pinpoint) paragraphs.

| Decade | Cleaned | Bench size known | Numbered paragraphs | ocr share |
|---|---|---|---|---|
| 1950s | 1004 | 87.1% | 5.3% | 100.0% |
| 1960s | 3170 | 88.5% | 3.6% | 98.9% |
| 1970s | 2928 | 89.9% | 7.0% | 100.0% |
| 1980s | 2700 | 91.5% | 14.4% | 99.9% |
| 1990s | 6494 | 94.7% | 15.6% | 100.0% |
| 2000s | 9091 | 96.2% | 52.2% | 100.0% |
| 2010s | 7931 | 98.6% | 98.2% | 76.7% |
| 2020s | 5092 | 99.8% | 99.2% | 0.0% |

| Paragraph check | Judgments |
|---|---|
| With a numbered paragraph over 20,000 characters | 1209 |
| With more than one Opinion | 313 (0.8%) |

| Bench size | Judgments |
|---|---|
| 1 | 61 |
| 2 | 27130 |
| 3 | 7198 |
| 4 | 451 |
| 5 | 1572 |
| 6 | 69 |
| 7 | 68 |
| 8 | 10 |
| 9 | 15 |
| 11 | 4 |
| unknown | 1832 |

## Judgments without an English PDF

In those Reporter years' metadata, but in no English tar. Known upstream gaps: `docs/known-bucket-gaps.md`.

- `1999_2_834_856`
- `1999_2_857_879`
- `2023_10_160_288`
- `2023_3_30_compressed`
- `S_1996_6_631_656`

## Extraction errors

None.

## Cleaning errors

None.

## Disk use

The app's own files and large Postgres tables and indexes. This section changes with the disk, not the Snapshot, so two runs can differ here.

| Item | Size |
|---|---|
| tars | 21.14 GB |
| raw text | 1.29 GB |
| cleaned text | 1.60 GB |
| postgres table citations | 384.5 MB |
| postgres table masked_cases | 261.0 MB |
| postgres table treatments | 107.1 MB |
| postgres table paragraphs | 104.0 MB |
| postgres table judgments | 76.3 MB |
| postgres index citations_pkey | 62.6 MB |
| postgres index treatments_citation_id_source_key | 62.5 MB |
