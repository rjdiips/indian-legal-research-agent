Golden raw texts for cleaning, paragraph and Bench size tests: PyMuPDF page text joined by `\f`,
exactly as `corpus/raw_text.py` writes it. Named `<path>.txt`.

- `S_1996_4_314_315`, `S_2003_2_63_65`, `2017_7_348_348` (`ocr`), `2024_4_598_605` (`born_digital`):
  extracted from the PDFs in `../fixtures/english_mini.tar`.
- `1950_1_453_459`, `1961_3_813_820` (main sample), `1983_3_321_336` (dev sample): data-gate texts
  (`project-prds/data-gates/raw/legal/text/`), all `ocr`.
- `2015_2_37_50`, `2015_7_1_9`, `2016_4_157_170` (`ocr`), `2019_18_990_994`, `2023_1_1105_1110`,
  `2023_4_585_595` (`born_digital`): ticket 03's extraction of the real corpus.
- `2014_14_185_186` (`ocr`): ticket 09's example, from the real corpus; a stamp on page 2 comes out
  as a block of symbol lines, and its margin letters are misread (`h`, `s·`, `B Nidhi Jain`).
- `2025_4_2742_2752` (`born_digital`): ticket 07, paragraphs numbered `1)` on a line of their own.
- `2023_16_1209_1524` (`born_digital`, trimmed): ticket 10, the same-sex marriage Judgment with four
  Opinions, each numbered from 1. Page 1 is whole. Each later page keeps only its lines that start
  with a paragraph marker or name an author, cut to 60 characters and closed with a full stop
  (41 KB of the 757 KB raw text).

`citations/<path>.json`: the expected Citations of a golden text (`test_citations.py`), checked by hand
against the cleaned text. Ticket 01 covers SCR and INSC strings in `2014_14_185_186`,
`2016_4_157_170`, `2017_7_348_348` and `2023_4_585_595`. Two damaged strings in `2016_4_157_170`
(`200.5 (3) SCR 666`, `11.)9_6 (3) SCR 532`) are not parsed yet.
Ticket 02 adds every other reporter form and the cited paragraph and author. It adds
`2015_2_37_50` (SCALE, `sec` for SCC), `2020_4_476_479` (JT), `2023_16_859_871` (AIR SC and High
Court, ILR, SCC OnLine, `2022:INSC: 926`), `2025_4_2742_2752` (QB, AC) and `2023_16_1209_1524`
(four Opinions, no citation strings). `2023_16_1209_1524_pages` gives strings in each Opinion.
Not parsed: `(2000) s sec 151` (`2015_2_37_50`), `1997 (4) All ER 225` and `(1999 [4] All ER 449)`
(`2023_16_1209_1524_pages`). `(2007) I SCC 4 77` (`2016_4_157_170`) is read as page 4.

- `2020_4_476_479` (`born_digital`), `2023_16_859_871` (`born_digital`): ticket 02, raw text from the
  real corpus.
- `2023_16_1209_1524_pages` (`born_digital`, trimmed): ticket 02. The `2023_16_1209_1524` golden with
  four raw pages put back whole (pages 200, 215, 269 and 309 of the PDF, one in each Opinion), so
  each Opinion holds citation strings.

Ticket 06 adds Supra mentions and Short names (`matches`, `refers_to`) to every expected file, and
`2019_18_990_994` (its raw text was already here): "Ram Avtar (supra)" links to the name-only
Citation "Union of India and Ors. Versus Ram Avtar" through the party that is not a Generic party.
Known misses in the expected files: the running title `UNION OF INDIA & ORS. v. WING COMMANDER ...`
in `2019_18_990_994` is read as a case name (ticket 05 own-title rule); "Justice KS Puttaswamy (9J)
(supra)" and "Private Limited’s case (supra)" (from "Virgo Industries (Eng.) Private Limited")
match no earlier case.

Ticket 08 adds pattern Treatments. Expected Treatment sentences are in `treatments/<path>.json`,
checked by hand. New raw texts from the real corpus (all `born_digital` except `2015_12_190_201`,
`ocr`): `2018_6_683_687` (true `overruled`: "we overrule ... MSP Infrastructures Ltd. (supra)"),
`2015_12_190_201` (negated: "was not overruled"), `2022_2_120_125` (overruled objections),
`2021_7_528_531` (third case: "has been expressly overruled by this Court in"), `2018_12_885_894`
(`multi_case`: two High Court cases "are overruled"), `2018_14_1230_1235` (`followed`: "We follow"),
`2019_3_529_534` (`distinguished`: "is distinguishable on facts") and `2020_1_120_124` (`doubted`:
"refer the issue ... to a larger Bench"). Known misses: "MSP Infrastructures Ltd. (supra)" links to
no earlier Citation (the earlier name says "Infrastructure"), so the `overruled` sentence reaches no
Resolved Citation; `2015_12_190_201` gives one unlinked `distinguished` sentence from a quoted
definition ("is distinguishable from the one ..."); in `2018_12_885_894` "Murugan" inside
"M. Siluvai Murugan @ Murugan (supra)" is read as a Short name.

`headnotes/<path>.json`: the expected headnote labels of a golden text (`test_headnotes.py`), checked by
hand against the cleaned text. Ticket 11 adds `2019_12_516_531` (from the real corpus):
"HUDA v. Sunita (2005) 2 SCC 479 – overruled.", three more dashed lists and a `Case Law Reference`
table. The name before `(2018) 9 SCC 40` is not read as a Citation, so that case is the string alone.
