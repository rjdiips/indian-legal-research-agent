# 06: Supra mentions and Short names

**What to build:** `cite` links each Supra mention ("Ram Singh (supra)") and each Short name ("Kesavananda") to the earlier Citation of that case in the same Judgment, in any Opinion. After Resolution, the mention gets the earlier Citation's Cited Judgment, with the method `supra` or `short_name`. Generic parties never count as Short names. See the [spec](../spec.md) and the glossary.

The link to the earlier Citation is made in the pure parsing function. Copying the Resolution is SQL after all other methods.

**Blocked by:** 05

**Status:** resolved

- [x] A golden Judgment with a Supra mention links it to the right earlier Citation.
- [x] A golden Judgment with a bare Short name links it the same way.
- [x] A Supra mention or Short name that matches no earlier case stays Unresolved. It is never searched for across the corpus.
- [x] A Supra mention or Short name that matches two earlier cases is an Ambiguous citation.
- [x] A fixed Generic party list ("State of …", "Union of India", "Commissioner of Income Tax" and others) has its own tests. No Generic party is used as a Short name.
- [x] A Supra mention whose earlier Citation is Unresolved stays Unresolved, but still records the earlier Citation it refers to.
- [x] In the Postgres test, a Supra mention gets the earlier Citation's Cited Judgment with the method `supra`.
- [x] Tests come first, at both seams.
