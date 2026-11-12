# 13: Partial `cite` run: parse only changed Judgments

**What to build:** A `cite` run parses again only the Judgments whose parse inputs changed. Unchanged Judgments are not read, parsed or written. Resolution, the crosswalk, the Treatment rows and both reports are still rebuilt over the whole corpus on each run, because new metadata and new crosswalk entries change old Citations too. A partial run must give the same rows and reports as a full rebuild. See the [spec](../spec.md).

This changes two spec decisions, so record the change in a new ADR before the code:
- "Rebuild, not update": after this ticket, a run rebuilds only changed Judgments.
- Ticket 08: pattern Treatment rows are no longer written while each Judgment is parsed. They are built from SQL after Resolution.

**Blocked by:** 12

**Status:** wontfix

## Gate: do this first

Do this ticket only if Resolution is not most of the run time.

1. Read the phase times of the real run in the comments of ticket 12.
2. Add the times of the Resolution phase: `resolve_by_string` through `resolve_by_link`, plus the crosswalk build.
3. If that sum is more than half of the run's wall time, stop. A partial run would save little, because it still runs Resolution in full. Set `**Status:** wontfix`, and add a `## Comments` entry with the phase times and this reason.
4. Otherwise, build the ticket as below. Record the phase times in the comments too.

## Design

1. **Fingerprint.** A new table, for example `cite_parses (path, fingerprint, parse_error, treatment_sentences, multi_case)`. The fingerprint is a SHA-256 over every input of `parse_judgment` and `EXTRACTOR_VERSION`. The inputs are `clean_text_sha256`, `title`, `case_id`, and the Opinion and paragraph boundaries.
2. **Parse step.** For each Judgment with cleaned text:
   - same fingerprint: skip it;
   - new Judgment or changed fingerprint: delete and reinsert its Citations in one transaction, as now, and update its `cite_parses` row.

   For a Judgment that no longer has cleaned text, delete its Citations and its `cite_parses` row.
3. **Keep all parse output.** Today two kinds of parse output are lost, and a skipped Judgment needs both:
   - The pattern label of an Unresolved Citation is deleted after `resolve_by_link`. Store the pattern label and the Treatment sentence offsets as new `citations` columns. Then a Citation that resolves in a later run still has its label.
   - Parse errors, `treatment_sentences`, `multi_case` and the linked-sentence ids exist only in `CiteReport`. Store the counts in `cite_parses`. Compute "Linked to a case" in SQL from the sentence offsets on each Citation. A Citation is inside at most one sentence.
4. **Rebuild after the parse step**, on every run:
   1. Reset the Resolution of every Citation: set `cited_path`, `method` and `candidates` to NULL. The methods fill only rows with `method IS NULL`, so without this reset old Resolutions never change.
   2. Run the methods in the current order. Rebuild the crosswalk in full, as now.
   3. Delete all `pattern` rows in `treatments`. Insert one row for each Resolved Citation, from the new `citations` columns.
   4. Write both reports from SQL and `cite_parses` only, not from `CiteReport`.
5. **`--full` option.** It ignores the fingerprints and parses every Judgment.

Raising `EXTRACTOR_VERSION` changes every fingerprint, so the next run parses every Judgment.

## Acceptance

- [ ] The gate is checked first, and the ticket comments record the phase times from ticket 12 and the decision.
- [ ] A new ADR records the change to "Rebuild, not update" and to how pattern Treatment rows are written.
- [ ] A new migration adds `cite_parses` and the new `citations` columns.
- [ ] A second run with no change parses no Judgment. The run log shows the count of skipped and parsed Judgments.
- [ ] Every Resolved Citation still has exactly one `pattern` Treatment row. Unresolved Citations have none.
- [ ] `--full` parses every Judgment. A run after a raised `EXTRACTOR_VERSION` also parses every Judgment.
- [ ] Tests come first, at the Postgres seam, on the fixture corpus. A full run, then a change, then a partial run gives the same `citations` and `treatments` rows and the same reports as one full run on the changed data. Compare all columns except `id`. Use one test for each change:
  - the cleaned text of one Judgment;
  - a new Judgment;
  - a Judgment with no cleaned text any more;
  - new metadata that resolves an old Unresolved Citation, and that Citation gets its pattern Treatment;
  - a new Parallel citation chain that adds a crosswalk entry used by an unchanged Judgment;
  - a changed `title` of one Judgment.
- [ ] The real run is timed twice: one full run and one partial run with no change. The ticket comments record both times.

## Comments

Gate checked on 2026-11-12, from the phase times in the comments of ticket 12 (default run, 32 workers, 8,998 Judgments, 2 min 39 s = 159 s wall time).

| Resolution phase | Seconds |
|---|---|
| `resolve_by_string` | 10.8 |
| `resolve_by_parallel` | 7.2 |
| `build_crosswalk` | 3.6 |
| `resolve_by_crosswalk` | 6.1 |
| `resolve_by_name` | 13.6 |
| `resolve_by_link` | 7.8 |
| Sum | 49.1 (31% of the run) |

With `--workers 1`, the sum is 36 s of 409 s (9%).

The ticket passes the gate: Resolution is not more than half of the run. We set it to `wontfix` anyway, for these reasons:
- The gate was written for a 16 min run. After ticket 12, a full run takes 2 min 39 s.
- A partial run with no change still runs all of Resolution (49 s). It also adds a reset of the Resolution of all 521,429 Citations and a rebuild of all 304,138 pattern Treatment rows. The estimate is 70–80 s for a partial run, so it saves about 1.5 min. This estimate is not measured.
- The cost is a new ADR, a migration, changes to two spec decisions, six tests and a fingerprint over every input of `parse_judgment`. A fingerprint that misses an input gives wrong rows with no error. A full rebuild cannot fail in this way.

Look at this again if a full run on the whole corpus (38,392 Judgments) becomes slow. Start a new ticket from these comments.
