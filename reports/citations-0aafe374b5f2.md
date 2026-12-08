# Citation Resolution: Snapshot `0aafe374b5f2ea9fdaabe9639d735a61feee647b4b978ed90df6e17e078f0686`

Extractor version `citations-7`. Scope: the whole `cite` run, that is every Judgment with cleaned text and all their Citations, from cleaned text of Snapshot(s) `0aafe374b5f2ea9fdaabe9639d735a61feee647b4b978ed90df6e17e078f0686`. Citations are resolved against all Judgments in the metadata.

Known limit: a `string` match can be wrong when OCR damaged the string. The data gate found 5 of 373 string matches wrong against the case name written with them. No correction is applied.

## Summary

| | Count |
|---|---|
| Judgments parsed | 38410 |
| Judgments with a parse error | 0 |
| Citations | 1248020 |
| Resolved | 590158 (47.3%) |
| Ambiguous citations | 85052 |
| Crosswalk entries | 17678 |
| Crosswalk conflicts dropped | 310 |

## Resolution rate by Citation category

The `supreme_court` rate covers citation strings only. Case names, Supra mentions and Short names have no string, so their category is `unknown`, even when they name a Supreme Court case.

| Category | Citations | Resolved | Rate |
|---|---|---|---|
| foreign | 20147 | 7 | 0.0% |
| high_court | 23191 | 344 | 1.5% |
| supreme_court | 451130 | 368944 | 81.8% |
| unknown | 753552 | 220863 | 29.3% |
| all | 1248020 | 590158 | 47.3% |

## Resolution by method

Share of the Citations in the column. Unresolved includes Ambiguous citations.

| Method | supreme_court | All |
|---|---|---|
| string | 155469 (34.5%) | 155469 (12.5%) |
| parallel | 60349 (13.4%) | 61118 (4.9%) |
| crosswalk | 134337 (29.8%) | 134337 (10.8%) |
| name | 18789 (4.2%) | 142567 (11.4%) |
| supra | 0 (0.0%) | 28320 (2.3%) |
| short_name | 0 (0.0%) | 68347 (5.5%) |
| Unresolved | 82186 (18.2%) | 657862 (52.7%) |

## Resolution rate by decade

By the Citing Judgment's Decision date.

| Decade | supreme_court Citations | Rate | All Citations | Rate |
|---|---|---|---|---|
| 1950s | 1830 | 92.0% | 36344 | 8.3% |
| 1960s | 6368 | 88.9% | 61070 | 14.9% |
| 1970s | 9798 | 83.5% | 54892 | 23.9% |
| 1980s | 12308 | 82.3% | 56344 | 35.3% |
| 1990s | 31155 | 74.1% | 112162 | 37.0% |
| 2000s | 77399 | 68.5% | 222910 | 41.5% |
| 2010s | 170858 | 84.2% | 377022 | 56.7% |
| 2020s | 141414 | 87.2% | 327276 | 60.3% |

## Supra mentions and Short names

| Kind | Citations | Share of all | Resolved |
|---|---|---|---|
| Supra mention | 68439 | 5.5% | 28320 |
| Short name | 214625 | 17.2% | 68347 |

## Parse errors

None.
