# Citation Resolution: Snapshot `0679ec43c6482b24ebb127151e20229714be98220c790285770996fd2fad6e44`

Extractor version `citations-7`. Scope: the whole `cite` run, that is every Judgment with cleaned text and all their Citations, from cleaned text of Snapshot(s) `0679ec43c6482b24ebb127151e20229714be98220c790285770996fd2fad6e44`. Citations are resolved against all Judgments in the metadata.

Known limit: a `string` match can be wrong when OCR damaged the string. The data gate found 5 of 373 string matches wrong against the case name written with them. No correction is applied.

## Summary

| | Count |
|---|---|
| Judgments parsed | 8998 |
| Judgments with a parse error | 0 |
| Citations | 521429 |
| Resolved | 304138 (58.3%) |
| Ambiguous citations | 35842 |
| Crosswalk entries | 14443 |
| Crosswalk conflicts dropped | 215 |

## Resolution rate by Citation category

The `supreme_court` rate covers citation strings only. Case names, Supra mentions and Short names have no string, so their category is `unknown`, even when they name a Supreme Court case.

| Category | Citations | Resolved | Rate |
|---|---|---|---|
| foreign | 5145 | 5 | 0.1% |
| high_court | 6909 | 73 | 1.1% |
| supreme_court | 224524 | 194447 | 86.6% |
| unknown | 284851 | 109613 | 38.5% |
| all | 521429 | 304138 | 58.3% |

## Resolution by method

Share of the Citations in the column. Unresolved includes Ambiguous citations.

| Method | supreme_court | All |
|---|---|---|
| string | 85108 (37.9%) | 85108 (16.3%) |
| parallel | 46166 (20.6%) | 46686 (9.0%) |
| crosswalk | 57316 (25.5%) | 57316 (11.0%) |
| name | 5857 (2.6%) | 62913 (12.1%) |
| supra | 0 (0.0%) | 19126 (3.7%) |
| short_name | 0 (0.0%) | 32989 (6.3%) |
| Unresolved | 30077 (13.4%) | 217291 (41.7%) |

## Resolution rate by decade

By the Citing Judgment's Decision date.

| Decade | supreme_court Citations | Rate | All Citations | Rate |
|---|---|---|---|---|
| 2010s | 83362 | 85.7% | 194806 | 55.2% |
| 2020s | 141162 | 87.1% | 326623 | 60.2% |

## Supra mentions and Short names

| Kind | Citations | Share of all | Resolved |
|---|---|---|---|
| Supra mention | 38350 | 7.4% | 19126 |
| Short name | 84480 | 16.2% | 32989 |

## Parse errors

None.
