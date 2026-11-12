# 01: Tracer: SCR and INSC Citations, end to end

**What to build:** A new `legal-agent cite` command reads every cleaned Judgment. It finds each SCR and INSC citation string and saves it as a Citation with its place (Opinion, Pinpoint paragraph, offsets in the cleaned text) and its Citation category. Then it resolves each one by `string`: an exact match against metadata of all Judgments, or a match on year and page when an SCR string has no volume and the match is unique. After one run, Citations and their Cited Judgments can be queried in Postgres. See the [spec](../spec.md).

The parsing is a pure function: one Judgment's text, Opinions and paragraphs in, Citations out, with no database. Resolution is SQL. All the logic and its SQL live in the package's `citations` module; the app only adds the CLI command (ADR-0001 as amended). Port the SCR and INSC forms from the data gate's `legal_rules.py`, test-first.

Prefactor in this ticket: delete the app's empty `graphdb` and `decisions/treatment` stubs.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] A new numbered migration adds the `citations` table with the spec's columns. The migrate runner applies it on a database that already has the corpus.
- [ ] Each Citation records its Opinion, its Pinpoint paragraph number (NULL in the unnumbered block) and its start and end offsets. The cleaned text between the offsets is the raw citation text.
- [ ] Each Citation has a Citation category. SCR and INSC strings are `supreme_court`.
- [ ] A `string` match links the Citation to exactly one Cited Judgment, across all Judgments in metadata, not only those with text.
- [ ] A string that matches no Judgment stays Unresolved, with no resolution method.
- [ ] A rerun deletes and reinserts each Judgment's Citations in one transaction. Two runs give identical rows.
- [ ] Each row records the Snapshot and the extractor version.
- [ ] A Judgment that fails to parse is logged with its error and skipped. The run goes on.
- [ ] Tests come first:
  - golden tests on at least three committed Judgments, with the expected Citations in a committed expected-output file per Judgment;
  - one Postgres end-to-end test on the fixture corpus in a test container, after `tests/integration/test_corpus_run.py`.
