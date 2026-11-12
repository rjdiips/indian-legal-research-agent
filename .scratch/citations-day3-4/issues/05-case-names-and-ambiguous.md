# 05: Case names, `name` resolution and Ambiguous citations

**What to build:** `cite` finds case names in the form "X v. Y" outside the Judgment's own title, and stores the case name written before each citation string. A name resolves by `name` when both parties match exactly one title, and the Cited Judgment's Decision date is on or before the Citing Judgment's. When a Citation matches more than one Judgment, it is stored as an Ambiguous citation with its candidate count and is never linked. The full method order is enforced: `string`, `parallel`, `crosswalk`, `name`. See the [spec](../spec.md).

Port the name detection and party normalisation from `legal_rules.py` (`detect_names`, `name_before`, `norm_party`), test-first.

**Blocked by:** 01

**Status:** ready-for-agent

- [ ] A golden Judgment gives its "X v. Y" Citations, and each citation string has the case name written before it.
- [ ] In the Postgres test, a name that matches one title resolves by `name`.
- [ ] A name whose only match was decided after the Citing Judgment stays Unresolved.
- [ ] A name that matches two titles is an Ambiguous citation with candidate count 2 and no Cited Judgment.
- [ ] A Citation that resolves by an earlier method keeps that method.
- [ ] Tests come first, at both seams.
