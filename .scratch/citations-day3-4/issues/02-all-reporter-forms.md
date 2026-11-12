# 02: All reporter forms, OCR repairs and cited Pinpoint text

**What to build:** `cite` also finds SCC, AIR, SCALE, JT, SCC OnLine, ILR and common foreign reporter strings. It repairs common OCR damage in them, as the data gate did. It never counts the Judgment's own citation. Each Citation gets the right Citation category (`supreme_court`, `high_court`, `foreign`, `unknown`). When a Judgment writes a paragraph or author next to a Citation ("para 1159, per Sikri CJ"), the Citation stores that text exactly as written. See the [spec](../spec.md).

Port the forms, the repairs and the own-citation exclusion from `legal_rules.py`, test-first. Non-SCR forms are not resolved in this ticket; tickets 03–05 resolve them.

**Blocked by:** 01

**Status:** resolved

- [x] Each listed reporter form is parsed from at least one golden Judgment.
- [x] A golden `ocr` Judgment with damaged strings gives the repaired Citations.
- [x] The Judgment's own citation never appears as one of its Citations.
- [x] High Court and foreign strings get the `high_court` and `foreign` categories and stay Unresolved.
- [x] The cited paragraph number and author text are stored exactly as written. A Citation with none stores NULL.
- [x] Each Citation in the multi-Opinion golden Judgment (`2023_16_1209_1524`) has the right Opinion number.
- [x] Tests come first, at the pure-parsing seam.
