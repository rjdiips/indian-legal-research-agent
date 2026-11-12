# 08: Treatment patterns

**What to build:** `cite` splits the cleaned text into sentences and gives each Resolved Citation exactly one pattern Treatment: `followed`, `distinguished`, `doubted`, `overruled`, or `neutral` when no signal is found. A Treatment is the Citing Judgment's own act (ADR-0004). Sentences that only report a third case get no label. A Treatment sentence that names more than one distinct case is a `multi_case` candidate with no label. See the [spec](../spec.md).

Port the treatment hits, sentence finding and negation rules from `legal_rules.py` and `07_treatment.py`, test-first. The sentence splitter must know legal abbreviations ("v.", "No.", "S.", "J.", "Ors.").

**Blocked by:** 06

**Status:** ready-for-agent

- [ ] A new migration adds the `treatments` table with the spec's columns, including the Treatment sentence offsets.
- [ ] Golden tests cover:
  - one true `overruled` sentence;
  - one negated "not overruled";
  - one overruled objection or plea;
  - one third-case sentence ("X was overruled in Y");
  - one `multi_case` sentence;
  - one sentence for each of `followed`, `distinguished` and `doubted`.
- [ ] Distinct cases are counted after Supra and Short name linking, so "A … A (supra)" is one case.
- [ ] `Para N` table rows and exact repeated sentences in one Judgment are excluded.
- [ ] In the Postgres test, every Resolved Citation has exactly one Treatment row with `source: pattern` and the extractor version. Unresolved Citations have none.
- [ ] A rerun rebuilds the Treatments with the Citations.
- [ ] Tests come first, at both seams.
