# 21: Fixes from verification 1b

**What to build:** Three masking fixes that verification 1b (2026-12-09) found after ticket 20. See the [spec](../spec.md), stories 5, 13 and 15, which now include these changes. Do this ticket before ticket 16.

**Blocked by:** 20

**Status:** resolved

All three fixes are in `mask` and `eval/masking.py`. `chunk` does not run again: the chunks, the windows and `chunk_terms` stay as they are. Each fix has tests that come first. Masker version becomes `3`.

### 1. Gold party words next to a marker (`leak_name`)

Ticket 20 drops a case when a Gold party word in 200 chunks or fewer is in the query. Ticket 20 read only cases that this rule dropped. Verification 1b read cases that it kept: 3,821 kept cases have a Gold party word (at least 4 letters, not Generic) in 201–3,000 chunks within 6 words of a `[CITATION]` marker. 22 of 25 read were real leaks, for example:

- "Burmah [CITATION] cases"
- "(See also [CITATION], Salem [[CITATION])"
- "Shree Vishal Printers Limited, [CITATION], Jaipur"
- "Kiran Si11g v. Chaman Paswan, [CITATION], referred to"
- "In [CITATION], Dhanbad and Others, [CITATION]"

The 3 that were not leaks were topic words far from a case name ("evacuee properties"). The script is `/tmp/claude-1000/s/501047054377/scratchpad/near_marker.py` (it may be gone; the rule above is enough to build it again).

- [x] Keep the ticket 20 rule (a distinctive word in `MAX_DISTINCTIVE_DOCUMENTS = 200` chunks or fewer, anywhere in the query).
- [x] Add a rule: drop the case as `leak_name` when a Gold party word with at least 4 letters, not part of a Generic party, in at most `MAX_NEAR_MARKER_DOCUMENTS = 3000` chunks, is within `NEAR_MARKER_WORDS = 6` words before or after a `[CITATION]` marker. Match a whole word, in any case, as `_leaks_word` does.
- [x] `Dropped.detail` is `"near_marker"` for this rule. The masked report gives `leak_name` by part: whole name, distinctive word, near marker.
- [x] Unit tests: "Burmah [CITATION] cases" drops when "burmah" is in 315 chunks; "illicit traffic in narcotics drugs" with no marker near does not drop when "narcotics" is in 713 chunks; a word in 3,001 chunks next to a marker does not drop; a Generic party's words never drop. The PRD §11 property test covers the new rule.
- [x] Measure, then record under `## Comments`:
  - the cases this rule drops;
  - a read of 20 of them, chosen by stable hash, with the share that are real leaks. If more than a quarter are not leaks, lower `MAX_NEAR_MARKER_DOCUMENTS` or `NEAR_MARKER_WORDS` and measure again;
  - a read of 20 **kept** cases chosen by stable hash among those that still hold any Gold party word of 4+ letters (any frequency, anywhere), with the share that are real leaks. Record it. Do not tune on it unless more than a quarter are leaks; then report it and stop for the owner.
- [x] Record the two constants with the measured reason, as for `MAX_DISTINCTIVE_DOCUMENTS`.

### 2. Window cases start after the judgment-start line (owner decision, 2026-12-09)

A Judgment with no numbered paragraphs has no point where its headnote ends, so its window cases include the editor's headnote, the "X v. Y, [CITATION], referred to." lists and the list of counsel. About 20–29% of window cases hold such a list; paragraph cases about 6% (false matches such as "followed by this Court"). Story 10 already leaves headnote Citations out for numbered Judgments.

- [x] A function finds the offset where the judgment proper starts in the cleaned text of a Judgment with no numbered paragraphs. Use the first match of lines such as "The Judgment of the Court was delivered by", "delivered the following Judgment", "JUDGMENT" alone on a line, or "<NAME>, J." opening the judgment. Write the patterns from the real texts: read at least 20 Judgments across the decades 1950–2010 before you fix the list. Verification 1b found a match in 16,602 of the 19,051 unnumbered Judgments with a rough pattern; report your number.
- [x] Only windows whose start is at or after that offset give cases. A window that holds the offset (starts before it, ends after it) does not give a case. A Judgment with no match keeps all its windows, and the report counts these Judgments.
- [x] The left-out Citations are counted in the report, like the Citations before the first numbered paragraph.
- [x] The search index does not change: the windows before the offset stay as `body` chunks.
- [x] Unit tests for the start-line function: one per pattern, a text with none (returns none), and a text where the phrase is quoted inside the headnote is not matched if the real line comes later (take the line pattern, not any phrase match, as the rule).
- [x] Record under `## Comments`: Judgments with a start line, window cases before and after by decade, and a read of 10 kept window cases chosen by stable hash, stating if any still holds headnote or counsel text.

### 3. Citation spans cut by a window edge

The sentence splitter can end a window inside a Citation span, for example after "Gangadhar Narsingdas Agarwal v. P.S.". 3,655 Citation spans cross a window edge; 1,122 are Resolved. `mask` takes only spans that start in the window, so the rest of the span ("Thrivikraman, (1972) …") starts the next window's query without a mask.

- [x] For a window case, mask every Citation span that overlaps the window (`c.start < end and c.end > start`), clipped to the window. The Gold set stays as today: Citations that start in the window.
- [x] Unit or integration test: a span that starts in window 1 and ends in window 2 is masked in both queries, and its Judgment is in the Gold set of window 1 only.
- [x] Do not change the chunker or its windows.

### At the end

- [x] Rerun `mask` on the real corpus (about 3 minutes). Commit the new masked report.
- [x] `make test` passes, and the integration tests pass (`-m integration`).
- [x] Record under `## Comments`: the masked cases by source and by decade, and the drops by reason and by `leak_name` part.

## Comments

Built on 2026-12-09 on the full-corpus Snapshot `0aafe374b5f2` (38,410 cleaned Judgments, 939,153
chunks). Masker version `3`.

**Fix 1, near marker.** `MAX_NEAR_MARKER_DOCUMENTS = 3000` and `NEAR_MARKER_WORDS = 6` in
`eval/masking.py`. The rule applies only to Gold party words with 4+ letters that are not part of a
Generic party. Applied to the 107,257 cases ticket 20 kept, it drops 4,146. A stable-hash read of 20
dropped cases found 19 real leaks, for example "Burmah [CITATION]", "[CITATION], Salem",
"Shree Vishal Printers Limited, [CITATION], Jaipur", "Kiran Singh v. Chaman Paswan, [CITATION]",
"Maharashtra State Electricity Board, [CITATION]", "[CITATION] (NCT of Delhi)" and
"[CITATION] Chopra v. State of Punjab". The other was "M/s. [CITATION] Enterprises" in a property
table: a Gold party word next to a marker, but not naming the case. Since the share of non-leaks is
under a quarter, I did not lower either constant. Verification 1b's rough script found 3,821 cases;
with the shipped tokenizer, `chunk_terms` frequencies and the 6-word/3,000-chunk limits the same
measure finds 4,146. The difference is the measuring script, not a looser rule. In the final run,
3,523 cases carry `near_marker` as their first `leak_name` part.

I also read 20 kept cases chosen by stable hash among the 16,577 kept cases that still hold any Gold
party word of 4+ letters (any frequency, anywhere). 6 of 20 (30%) were real leaks: the Gold name
left whole ("Maharashtra State Electricity Board, [CITATION]", "Patel Gordhandas' case"), a place
word above the document-frequency limit ("Delhi", "NCT of Delhi"), an OCR-glued token ("Choprav",
"Jaipur31"), or a partial common name ("Municipal Corporation of City of [CITATION]"). The other 14
were topic words ("committee", "public interest", "gift", "development"). **This is more than a
quarter, so I did not tune.** Per the ticket, the patterns are reported for the owner to decide on:
they are names that are not next to a marker, place words above `MAX_NEAR_MARKER_DOCUMENTS`, and
OCR-glued tokens.

**Fix 2, judgment start.** `judgment_start` in `eval/masking.py` finds the line for delivery lines
("Judgment of the Court was delivered by", "judgment of <panel> was delivered by", "delivered the
following Judgment", "following Order of the Court was delivered"), a line that is only
`JUDGMENT`, or a `<NAME>, J.-` line opening the judgment. A delivery phrase counts only when it
starts the line or a sentence in it, and only when it is not inside quotes. Patterns were written
after reading 24 cleaned texts across the decades 1950-2010, with OCR variants such as "delive'eed",
"pelivered" and "J udgme,nt oi". It found a start line in 16,533 of the 19,051 unnumbered Judgments
(86.8%); 2,518 have none and keep all their windows. Among the unnumbered Judgments with a Resolved
Citation, the report counts 9,070 with a start line and 1,362 without.

Candidate window cases (a body window with an earlier Resolved Citation that has text) fall from
41,842 to 30,499. By decade of the Citing Judgment, before: 1950s 1,433; 1960s 5,003; 1970s 5,526;
1980s 5,835; 1990s 10,273; 2000s 13,465; 2010s 159; 2020s 148. After: 1950s 1,140; 1960s 3,774;
1970s 4,155; 1980s 4,350; 1990s 7,179; 2000s 9,686; 2010s 86; 2020s 129. 32,755 Resolved Citations
before the start line are counted in the report and give no window case. A stable-hash read of 10
kept window cases found 1 that still holds headnote text (`S_2002_5_522_529`, whose text has no
delivery line); the other 9 were body argument. `chunk` did not run again; the windows and
`chunk_terms` are unchanged.

**Fix 3, spans cut by a window edge.** For a window case, `mask` now masks every Citation span that
overlaps the window, clipped to it, while the Gold set still holds only Citations that start in the
window. The integration test puts a span across words 398-401 of a long sentence: window 1 ends with
`[CITATION]`, window 2 opens with `[CITATION]`, and only window 1 has the Judgment in its Gold set.

**Real-corpus rerun.** `mask` took 3m01s. 95,510 cases and 142,667 Gold Judgments (107,257 and
166,208 after ticket 20). By source: `paragraph` 70,589 and `window` 24,921 (34,342 after ticket
20). Window cases by decade: 1950s 977; 1960s 3,169; 1970s 3,490; 1980s 3,418; 1990s 5,806; 2000s
7,887; 2010s 68; 2020s 106. All cases by decade: 1950s 991; 1960s 3,199; 1970s 3,603; 1980s 3,842;
1990s 7,042; 2000s 17,244; 2010s 31,071; 2020s 28,518. Dropped: `leak_name` 18,637 (whole name
12,188, distinctive word 2,926, near marker 3,523); `leak_citation` 5; `too_short` 1,271;
`cited_not_earlier` 327; `no_date` 0. The report is `reports/masked-0aafe374b5f2.md`.

`make test` passes (414 tests). `pytest -m integration` passes (134 tests).
