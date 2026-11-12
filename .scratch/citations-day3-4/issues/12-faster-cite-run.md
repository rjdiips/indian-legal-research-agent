# 12: Faster `cite` run: parallel parsing and batched writes

**What to build:** Make `legal-agent cite` run faster on the full corpus, with the same rows as now. Today one process parses each Judgment in turn. Each Judgment is then written to Postgres in its own transaction. See the [spec](../spec.md).

The last full run (2026-11-12, `citations-6`, 8,998 Judgments) took 16 min wall time, with only 6 min of Python CPU time. So parsing is at most 6 min of the run. The other 10 min is Postgres:
- the per-Judgment reads in `_parse` (`opinions` and `paragraphs` for each Judgment);
- the per-Judgment delete, insert and commit in `_save`;
- the Resolution SQL after the loop (`resolve_by_string` through `resolve_by_link`).

Do this in three steps:
1. **Measure.** Time each phase of `cite`. Find out which phase uses the 10 min that is not Python CPU.
2. **Parse in parallel.** `parse_judgment` is pure and each Judgment is independent. Run it in a process pool, one worker per core by default. The main process reads the database and writes to it. Workers get the text, Opinions, paragraphs, `path`, `case_id` and `title`, and return `Parsed`. Workers do not open database connections.
3. **Write in batches.** Fetch `opinions` and `paragraphs` for all Judgments in a few queries, not two per Judgment. Write the Citations and Treatments with `COPY` or multi-row inserts, in batches. Keep the rule from the spec: a Judgment's old rows are deleted and its new rows inserted in one transaction, so a failed run never leaves a Judgment half written. One transaction may hold a batch of Judgments.

The Resolution SQL after the loop is not in scope, unless step 1 shows it is the largest phase. If it is, record that in the ticket comments and leave the change for a new ticket.

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] `cite` logs the time of each phase: read, parse, write, and each Resolution step.
- [x] Parsing runs in a process pool. The worker count is a `cite` option. The default is the number of cores. `--workers 1` gives the current one-process behaviour.
- [x] Workers open no database connection.
- [x] A Judgment that fails to parse in a worker is logged with its error and skipped. The run goes on, as now.
- [x] Two runs, one with `--workers 1` and one with the default, give identical `citations` and `treatments` rows. Compare all columns except `id`.
- [x] Citation `id` order does not change what any row means. `refers_to` and `treatments.citation_id` still point at the right rows.
- [x] The Resolution and Treatment reports from a parallel run are identical to the committed reports.
- [x] The real run on the 8,998 Judgments is timed. The ticket comments record the old time (16 min), the new time and the time of each phase.
- [x] Tests come first:
  - a Postgres test that runs `cite` with 1 worker and with 2 workers on the fixture corpus, and checks identical rows and reports;
  - a test that a parse error in a worker is counted and skipped.

## Comments

Real runs on 2026-11-12, extractor version `citations-6`, Snapshot `0679ec43c648`, 8,998 Judgments, a 32-core machine. Each time is wall time in seconds.

| Phase | Old code | New, `--workers 1` | New, default (32 workers) |
|---|---|---|---|
| read | 7.6 | 0.7 | 0.9 |
| parse | 343.5 | 320.1 | 39.2 |
| write | 573.3 | 43.8 | 63.9 |
| `resolve_by_string` | 6.8 | 6.0 | 10.8 |
| `resolve_by_parallel` | 4.1 | 3.0 | 7.2 |
| `build_crosswalk` | 1.4 | 1.2 | 3.6 |
| `resolve_by_crosswalk` | 8.7 | 3.6 | 6.1 |
| `resolve_by_name` | 9.9 | 13.9 | 13.6 |
| `resolve_by_link` | 16.5 | 8.3 | 7.8 |
| drop unresolved Treatments | 6.2 | 5.7 | 3.2 |
| **whole command** | **16 min 18 s** | **6 min 49 s** | **2 min 39 s** |

- Step 1 (measure): the 10 min that was not Python CPU was the write phase. It took 573 s: one delete, insert and commit per Judgment. The Resolution SQL took 47 s in all. It is not the largest phase, so it stays out of scope.
- The old-code times come from a scratch script that timed the old loop phase by phase. Its "read" also holds the file read and hash check, which the new code does in the worker (so they count as "parse").
- Rows: all three runs give the same 825,567 `citations` and `treatments` rows. The comparison covers every column but `id`. A `refers_to` or `citation_id` link is compared as the citing path and start offset of the row it points at.
- Reports: `reports/citations-0679ec43c648.md` and `reports/treatments-0679ec43c648.md` from both new runs are the same as the committed files.
- A worker reads the cleaned file and checks its hash itself. The ticket said workers get the text. This way the hash work also runs in parallel, and the text is not sent to the worker. A changed file is a parse error inside the worker. The run records it and skips the Judgment.
- A batch is 500 Judgments in one transaction. A database error while a batch is read, or a crashed worker, stops the run. Batches written before it stay committed. A Judgment is never half written.
