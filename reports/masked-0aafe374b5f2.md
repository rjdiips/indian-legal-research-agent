# Masked retrieval cases: Snapshot `0aafe374b5f2ea9fdaabe9639d735a61feee647b4b978ed90df6e17e078f0686`

Masker version 3. Decades are by Decision date.

## Cases

|  | Count |
|---|---|
| Cases | 95510 |
| Gold Judgments | 142667 |

Gold set size (4 means 4 or more):

| Gold set size | Cases |
|---|---|
| 1 | 68234 |
| 2 | 17044 |
| 3 | 5684 |
| 4+ | 4548 |

## Left out

Cases left out:

| Reason | Cases |
|---|---|
| leak_name | 18637 |
| leak_citation | 5 |
| too_short | 1271 |
| no_date | 0 |

`no_date` means the Citing Judgment or a Gold Judgment has no Decision date.
`leak_name` by part:

| Part | Cases |
|---|---|
| Whole name | 12188 |
| Distinctive word | 2956 |
| Near marker | 3493 |

Gold Judgments in the 19913 cases dropped after masking: 53076. The Gold Judgments above are only those of kept cases.

Cited Judgments kept out of a Gold set (one per paragraph and Judgment). `cited_not_earlier` is a Resolution error: a Judgment cannot cite a later one.

| Reason | Cited Judgments |
|---|---|
| cited_not_earlier | 327 |

Resolved Citations outside the numbered paragraphs (a paragraph case never uses them):

| Place | Resolved Citations |
|---|---|
| Before the first numbered paragraph (headnote, `Case Law Reference` lists) | 250442 |
| In the unnumbered block of Judgments with no numbered paragraphs (window cases) | 98329 |
| Elsewhere without a paragraph number | 12 |

Of the unnumbered block, 32755 Resolved Citations fall before the judgment-start line and give no window case.
Judgments with no numbered paragraphs that have a Resolved Citation: 9070 with a judgment-start line, 1362 without (all their windows are kept).

Cited Judgments without text (one per paragraph and Judgment, or one per Judgment with no numbered paragraphs), by decade of the Cited Judgment:

| Decade | Cited Judgments without text |
|---|---|
| 1990s | 18 |

## Cases by source

| Source | Cases |
|---|---|
| paragraph | 70589 |
| window | 24921 |

## Cases by decade of the Citing Judgment

| Decade | Cases |
|---|---|
| 1950s | 991 |
| 1960s | 3199 |
| 1970s | 3603 |
| 1980s | 3842 |
| 1990s | 7042 |
| 2000s | 17244 |
| 2010s | 31071 |
| 2020s | 28518 |

## Cases by Text quality of the Citing Judgment

| Text quality | Cases |
|---|---|
| ocr | 58979 |
| born_digital | 36531 |

## Gold Judgments

By decade of the Gold Judgment:

| Decade | Gold Judgments |
|---|---|
| 1950s | 11122 |
| 1960s | 16496 |
| 1970s | 14404 |
| 1980s | 15275 |
| 1990s | 23721 |
| 2000s | 32653 |
| 2010s | 23192 |
| 2020s | 5804 |

By resolution method (the most exact one in the paragraph):

| Method | Gold Judgments |
|---|---|
| crosswalk | 60376 |
| name | 24110 |
| short_name | 21837 |
| string | 20094 |
| supra | 16246 |
| parallel | 4 |

## Queries

| Words per query | Value |
|---|---|
| Median | 291 |
| 95th percentile | 825 |

Cases whose query keeps pinpoint text after a marker (`para 1159, per Sikri CJ`): 590.

## Sample cases (5, chosen by hash)

### `5c2c7dfa593c811ab6a12d2bd66c9b7b` (2022_7_259_266, paragraph 10)

> 10. Shri Raval further submitted that the learned Single Judge of the High Court has rightly held that a mere agreement to alienate cannot be enforced against a son on the ground that the agreement was effected by the father for a consideration which was formed by his own antecedent debts. Shri Raval further submitted that a perusal of the plaint itself 1 [CITATION] would reveal that the plaintiff himself has admitted that the suit property was owned by the defendant, his wife and three sons. The learned Senior Counsel submitted that in view of this admission, the suit filed by the plaintiff was itself not tenable. He further submitted that the Appellate Court, after having held that the trial court has erred in holding that the suit property was the exclusive property of the defendant but was in fact a joint property of the defendant, his wife and his three sons, has erred in dismissing the appeal filed by the defendant. He too relies on the judgment of this Court in the case of [CITA…

Gold: KASTURI versus IYYAMPERUMAL AND ORS.; MUMBAI INTERNATIONAL AIRPORT PVT. LTD. versus REGENCY CONVENTION CENTRE & HOTELS PVT. LTD.; POONAM versus STATE OF U.P. & ORS.

### `29cb8a05705b6e3515baabf854347c49` (2019_10_811_840, paragraph 29)

> 29. The High Court relied on certain observations in the case of [CITATION], Etc. v. Union of India6, which is commonly referred to as ‘the Princes Privy Purses case’.  This case mainly dealt with the issue as to what are the executive powers of the State and whether the Union by executive directions could withdraw the privy purses and other privileges which had been guaranteed to the rulers. The Court held that the executive had no power to flout the mandate of the Constitution and since the guarantees given by the agreements had been recognised in the Constitution, they could not be taken away by the executive orders.

Gold: H. H. MAHARAJADHIRAJA MADHAV RAO JIWAJI RAO SCINDIA BAHADUR & ORS.  versus UNION OF INDIA

### `91c9ce85b570d2b49468975651190a60` (2023_12_753_766, paragraph 19)

> 19. The contrary view of two judges in [CITATION] was elucidated in the judgment of Justice S.C. Agarwal. The learned Judge observed that the expression “in respect of” would have to be construed in its true perspective. The minority recognized that while the object and purpose of Article 105(2) of the Constitution is to enable Members of Parliament to speak freely or to cast their votes without fear of consequences an interpretation that places Members of Parliament above the law would be repugnant to the healthy functioning of a parliamentary democracy. In this context, the divergence in the views of Justice S C Agarwal (speaking for two judges) with that of Justice S.P Bharucha (speaking for two judges) emerges from the following extract (paragraph 47 at page 673): “47. As mentioned earlier, the object of the immunity conferred under Article 105(2) is to ensure the independence of the individual legislators. Such independence is necessary for healthy functioning of the system of par…

Gold: SUB-COMMITTEE ON JUDICIAL ACCOUNTABILITY versus UNION OF INDIA AND ORS.

### `9af96072d343df8aa81397c2f667a880` (2023_7_26_84, paragraph 13)

> 13. The third principle, in his submission, was that the doctrine of inherent powers, as noticed by this Court in [CITATION] and suggested by the Report of the Task Force on Judicial Impact Assessment (chaired by Justice (Retd) M Jagannadha Rao) would require the Judiciary to compel payment of reasonable sums of money to carry out its constitutionally mandated responsibilities. To this end, he also relied on Article 50 of the Constitution which mandates that “The State shall take steps to separate the judiciary from the executive in the public services of the State.”

Gold: BRIJ MOHAN LAL versus UNION OF INDIA & ORS.

### `3fcf96cb25df2d54a7c24c47023a0395` (2024_1_549_603, paragraph 31)

> 31.	 In the case of State through Central Bureau of Investigation, [CITATION] -vs- [CITATION] [[CITATION]] certain persons who were not public servants were being tried with a public servant in relation to offences outside the purview of the 1988 Act. The public servant however was implicated in offences under the aforesaid statute. It has been held and observed in this judgment:- “46. We may now examine Criminal Appeal No. 161 of 2011, where the FIR was registered on 2-7-1996 and the charge-sheet was filed before the Special Judge on 14-9- 2001 for the offences under Sections 120-B, 420 IPC read with Sections 13(2) and 13(1) of the PC Act. Accused 9 and 10 died even before the charge-sheet was sent to the Special Judge. The charge against the sole public servant under the PC Act could also not be framed since he died on 18-2-2005. The Special Judge also could not frame any charge against non-public servants. As already indicated, under sub-section (3) of Section 4, the Special Judge c…

Gold: CHIRANJILAL SHRILAL GOENKA(DECEASED) THROUGH LR versus JAGJIT SINGH AND ORS.; STATE OF PUNJAB versus DAVINDER PAL SINGH BHULLAR & ORS. ETC; STATE THROUGH CBI NEW DELHI versus JITENDER KUMAR SINGH; STATE OF TAMIL NADU versus PARAMASIVA PANDIAN
