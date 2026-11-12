# 11: Headnote labels as a separate Treatment signal

**What to build:** `cite` reads the editorial labels in each Judgment's headnote and writes them as Treatments with `source: headnote`. A headnote label is a suffix after a list of cases, such as "– overruled" or "– relied on", or a row in a `Case Law Reference` table. The Treatment report gets a separate headnote section. It compares headnote labels with pattern labels. The pattern labels do not change. See the [spec](../spec.md) and PRD §5 and §10.

A headnote label is the editor's summary of what the Citing Judgment did. It is not the Citing Judgment's own sentence. ADR-0004 defines a pattern Treatment as the Citing Judgment's own act, so headnote labels need their own `source`. Report and measure them separately (PRD §10: "Results for headnote labels, reported separately").

**Blocked by:** 10

**Status:** ready-for-agent

## Label map

| Headnote suffix | Label |
|---|---|
| overruled | `overruled` |
| relied on, followed, approved | `followed` |
| distinguished | `distinguished` |
| doubted, referred to a larger Bench | `doubted` |
| referred to, cited | `neutral` |

"Affirmed", "reversed", "set aside" and "modified" are appeal outcomes for the decision under appeal. They are not Treatments of a precedent. Do not label them. Record their count in the report.

## Acceptance criteria

- [ ] A new migration adds `headnote` to the `source` CHECK on `treatments`.
- [ ] `cite` finds headnote suffixes and `Case Law Reference` rows in the cleaned text. One suffix applies to every case in the list before it, back to the previous suffix or the start of the list.
- [ ] Each headnote label is linked to the Resolved Citation for that case in the headnote list. It is written as one Treatment row with `source: headnote`, the extractor version and the offsets of the label text. A case in the list with no Resolved Citation gets no row. The report counts these cases.
- [ ] Golden tests cover:
  - one single case with "– overruled";
  - one list of three cases with one "– overruled" suffix;
  - one list with "– relied on" followed by a second list with "– referred to";
  - one `Case Law Reference` table;
  - one "– affirmed" suffix, which gets no label;
  - "–" and "-" as the dash.
- [ ] The Treatment report has a separate "Headnote labels" section. It gives:
  - the count of each headnote label;
  - the number of Judgments with at least one headnote label;
  - the number of distinct Cited Judgments with at least one headnote `overruled`;
  - the count of unlabelled appeal outcomes;
  - an agreement table of headnote label against pattern label, per (Citing Judgment, Cited Judgment) pair. The headnote and the body hold separate Citation rows for the same case, so compare by pair, not by Citation row.
- [ ] The report states that headnote labels are editorial silver labels, and that it does not measure their precision.
- [ ] The report gives the number of pattern Treatments whose sentence is inside a headnote label list. If this number is not zero, the pattern labels already count some editorial labels as the Citing Judgment's own act. Record the number in the ticket comments, and open a new `needs-triage` ticket to fix it. Do not fix it in this ticket.
- [ ] The Postgres end-to-end test checks the headnote rows and the report section on the fixture corpus.
- [ ] A rerun rebuilds the headnote Treatments with the Citations.
- [ ] The real-run report is committed. The ticket comments record the headline counts.
- [ ] Tests come first, at both seams.

## Out of scope

- Headnote and section splitting. Find the label lists in the cleaned text as it is.
- Any change to the pattern labels or their rules.
- Precision of headnote labels. The Day 8 audit can sample them.

## Comments

Triage on 2026-11-12. Decision: do this before Day 8, with its own `source: headnote`.

Counts in the 8,998 cleaned Judgments (`grep` over `data/sc-judgments/text/clean/*.txt`):
- `Case Law Reference` appears in 5,307 Judgments (59%).
- A "– overruled" suffix appears 106 times in 81 Judgments. The pattern run found only 44 distinct Cited Judgments with an `overruled` Treatment, so headnotes give a real second signal for the rarest label.

Reasons:
- PRD §10 requires headnote results, reported separately.
- Agreement between headnote and pattern labels is a free check on the pattern labels before the Day 8 audit. It can also show where to focus the audit sample.
- One suffix often covers a list of several cases. ADR-0004 gives a multi-case pattern sentence no label, so headnotes need their own rule.
- The data has noise. Example: "Info Park Kerala v. Assistant Commissioner of Income Tax (2008) 4 KLT 782 - overruled" names a High Court decision under appeal. So measure this signal separately. Do not merge it into the pattern labels.
