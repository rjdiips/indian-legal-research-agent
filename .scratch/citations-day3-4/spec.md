# Citations and Treatment (PRD-004 Days 3–4)

Status: ready-for-agent

Settled in a grilling session on 2026-11-12. See [GLOSSARY.md](../../GLOSSARY.md) (sections *Citations* and *Treatment*), [ADR-0001](../../docs/adr/0001-postgres-in-docker-single-store.md) (amended 2026-11-12), [ADR-0003](../../docs/adr/0003-pinpoint-is-opinion-plus-number.md) and [ADR-0004](../../docs/adr/0004-treatment-is-the-citing-judgments-own-act.md).

## Problem Statement

The corpus holds 8,998 cleaned Judgments, but the app does not know which decisions they cite or how they treat them. With no citation graph, the app cannot do three things:
- It cannot warn that a passage it found comes from a case that a later Judgment overruled (PRD G3, UC-2).
- It cannot answer as of a date (UC-3).
- It cannot build the masked-citation retrieval test set (Day 5).

Three facts make the work hard:
- Metadata holds only SCR and INSC citation strings. Most citations in the text are SCC or AIR strings.
- Most sentences that say "overruled" name the case by a Short name or a Supra mention, not by a citation string. The data gate found only 6 of 45 true sentences with a parseable citation.
- The basic "overruled" pattern was only 54% precise in the gate, and the PRD goal is ≥ 90%.

## Solution

One command, `legal-agent cite` (also run by `legal-agent run`), does six things:
1. It reads every cleaned Judgment and finds each Citation in its text, with its place (Opinion, Pinpoint paragraph, offsets) and its Citation category.
2. It builds a crosswalk from SCC and AIR strings to Judgments, from the Parallel citations in the whole corpus.
3. It resolves each Citation to exactly one Cited Judgment, or leaves it Unresolved. The methods are `string`, `parallel`, `crosswalk`, `name`, `supra` and `short_name`.
4. It gives each Resolved Citation one pattern Treatment: `followed`, `distinguished`, `doubted`, `overruled` or `neutral`.
5. It saves everything to Postgres, stamped with the Snapshot and the extractor version.
6. It writes two reports: one on Resolution (Day 3) and one on Treatment (Day 4).

Two graph queries then answer "what does this Judgment cite" and "what later Judgments cite it and how", both as of a date.

## User Stories

### Extraction

1. As a developer, I want every citation string in a Judgment's cleaned text found and parsed, so that the graph starts from the text and not only from metadata.
2. As a developer, I want SCR, INSC, SCC, AIR, SCALE, JT, SCC OnLine, ILR and common foreign reporter forms parsed, so that most Supreme Court citations can be resolved.
3. As a developer, I want common OCR damage in citation strings repaired, as in the data gate, so that scanned Judgments are not left behind.
4. As a developer, I want the Judgment's own citation never counted as a Citation, so that a Judgment does not cite itself.
5. As a developer, I want case names in the form "X v. Y" found as Citations, so that name resolution has input.
6. As a developer, I want each Citation to record its Opinion, its Pinpoint paragraph number and its character offsets in the cleaned text, so that a reader and the verifier can find the exact mention (ADR-0003).
7. As a developer, I want a Citation in the unnumbered block of a Judgment to record no paragraph number, not a guessed one.
8. As a developer, I want each Citation to have a Citation category (`supreme_court`, `high_court`, `foreign`, `unknown`), so that unresolvable courts do not hide the real Resolution rate.
9. As a developer, I want the strings of a Parallel citation grouped together, so that one resolved string can resolve the others.
10. As a developer, I want each string in a Parallel citation stored as its own Citation, so that no mention is lost.
11. As a developer, I want the cited paragraph number and the author text stored exactly as written ("para 1159, per Sikri CJ"), so that a later step can link them to an Opinion of the Cited Judgment.
12. As a developer, I want the case name written before a citation string stored with that Citation, so that Short names can be made from it later in the same Judgment.

### Resolution

13. As a developer, I want an SCR or INSC string resolved by an exact match against metadata (`string`), so that the most exact evidence is used first.
14. As a developer, I want an SCR string with no volume matched on year and page when that is unique, as in the gate.
15. As a developer, I want a string chained to a `string`-resolved string resolved to the same Judgment (`parallel`).
16. As a developer, I want a crosswalk built from all Parallel citations in the corpus, so that a standalone SCC or AIR string can be resolved (`crosswalk`).
17. As a developer, I want a crosswalk entry dropped when chains disagree on its Judgment, and the dropped entries counted, so that bad OCR does not create false links.
18. As a developer, I want a case name resolved when both parties match one title (`name`), so that citations with damaged or missing strings can still link.
19. As a developer, I want a `name` match accepted only when the Cited Judgment's Decision date is on or before the Citing Judgment's Decision date, so that a Judgment never "cites" a later one.
20. As a developer, I want the methods tried in the order `string`, `parallel`, `crosswalk`, `name`, then `supra` / `short_name`, stopping at the first one that gives exactly one Judgment.
21. As a developer, I want a Citation that matches more than one Judgment stored as an Ambiguous citation with its candidate count, and never linked, so that Treatment never goes to the wrong case.
22. As a developer, I want `high_court`, `foreign` and `unknown` Citations stored with no link, so that they are counted but not falsely resolved.
23. As a developer, I want Citations resolved against all 38,397 Judgments in metadata, not only those with text, so that a 2020 Judgment can link to a 1965 case whose text is not downloaded.

### Supra mentions and Short names

24. As a developer, I want "Ram Singh (supra)" linked to the earlier Citation of Ram Singh in the same Judgment (`supra`), so that later mentions get the same Cited Judgment.
25. As a developer, I want a bare Short name such as "Kesavananda" linked the same way (`short_name`), but only when it matches a case cited earlier in the same Judgment.
26. As a developer, I want a Supra mention or Short name that matches no earlier case left Unresolved, never searched for across the corpus.
27. As a developer, I want a Supra mention or Short name that matches two earlier cases stored as an Ambiguous citation.
28. As a developer, I want Generic parties ("State of …", "Union of India", "Commissioner of Income Tax" and others in a tested list) never used as Short names, so that they do not match many cases.
29. As a developer, I want earlier Citations in any Opinion of the Judgment to count, so that a concurring Opinion can refer to a case the leading Opinion cited.
30. As a developer, I want a Supra mention linked to an earlier Citation that is itself Unresolved to stay Unresolved, but still record which earlier Citation it refers to.

### Treatment

31. As a developer, I want the cleaned text split into sentences with a splitter that knows legal abbreviations ("v.", "No.", "S.", "J.", "Ors."), so that Treatment sentences are not cut in the middle.
32. As a developer, I want a sentence with a Citation and treatment language labelled `followed`, `distinguished`, `doubted` or `overruled`, using the PRD signal words.
33. As a developer, I want negated uses ("not overruled", "need not be doubted") excluded, so that precision rises from the gate's 54%.
34. As a developer, I want overruled objections, pleas, contentions and requests to overrule excluded, as found in the gate.
35. As a developer, I want sentences that only report what a third case did ("X was overruled in Y") given no label on X, because a Treatment is the Citing Judgment's own act (ADR-0004).
36. As a developer, I want a Treatment sentence that names more than one distinct case recorded as a `multi_case` candidate with no label, and counted (ADR-0004).
37. As a developer, I want `Para N` table rows and exact repeated sentences in one Judgment excluded, as in the gate.
38. As a developer, I want every Resolved Citation to get exactly one pattern Treatment row, `neutral` when no signal is found, so that a missing row is always a bug.
39. As a developer, I want each Treatment to store its Treatment sentence and its offsets, so that a reader can see why the label was given.
40. As a developer, I want each Treatment marked `source: pattern` with the extractor version, so that Day 8 decision-model labels can sit beside it.

### Graph queries

41. As a researcher, I want `get_citations(id, "out", as_of_date)` to list the cases a Judgment cites, with their places and methods.
42. As a researcher, I want `get_citations(id, "in", as_of_date)` to list the later Judgments that cite a case, counting only those decided on or before `as_of_date`, so that I can see the law as it stood on that date.
43. As a researcher, I want `get_treatment(id, as_of_date)` to list the Treatments that later Judgments gave a case, each with its Treatment sentence, label, source and Citing Judgment.
44. As a researcher, I want `get_treatment` to return `unknown` when no Treatment is found, never "good law".
45. As a researcher, I want several Citations from one Citing Judgment to the same case grouped under that Judgment, so that one Judgment does not look like many.
46. As a developer, I want a Citing Judgment with no Decision date excluded from any `as_of_date` query and counted, not treated as recent or old.

### Runs, rebuilds and reports

47. As a developer, I want `legal-agent cite` to rebuild all Citations and Treatments for each Judgment (delete, then insert), so that reruns give the same result.
48. As a developer, I want each row stamped with its Snapshot and extractor version, so that every derived artefact names its source.
49. As a developer, I want `legal-agent run` to include the citation step after cleaning, so that one command builds everything.
50. As a developer, I want a Judgment that fails to parse recorded with its error and skipped, not to stop the run.
51. As a developer, I want the Day 3 report to give the Resolution rate by method, by decade and by Citation category, with `supreme_court` alone and with all categories.
52. As a developer, I want the Day 3 report to give the share of Citations that are Supra mentions or Short names, and how many of them resolved.
53. As a developer, I want the Day 3 report to give the crosswalk size, the dropped conflicts and the Ambiguous citation count.
54. As a developer, I want the Day 4 report to give the count of each label, the `multi_case` count and the share of Treatment sentences linked to a case.
55. As a developer, I want the Day 4 report to give the number of distinct Cited Judgments in the corpus with at least one `overruled` Treatment, not only a sentence count, as the gate asked for.
56. As an evaluator, I want both reports saved under `reports/` and named by Snapshot, like the corpus report.

## Implementation Decisions

- **Code home.** All Day 3–4 logic, including its SQL, lives in the package's `citations` and `treatment` modules. The app only adds the `cite` CLI command and calls it from `run`. Delete the app's empty `graphdb` and `decisions/treatment` stubs, so each feature has one home (ADR-0001 as amended).
- **Pure parsing core.** One function takes one Judgment's cleaned text, Opinions and paragraphs, and its own path and citation. It returns:
  - the Citations, each with its place, Citation category, Parallel citation group, case name and cited Pinpoint text;
  - the links from Supra mentions and Short names to earlier Citations in the same Judgment;
  - the Treatment sentences and their pattern labels, or a `multi_case` mark.

  It uses no database. A Supra mention or Short name links to an earlier Citation, not to a Judgment. Its Cited Judgment comes from that earlier Citation after Resolution.
- **Resolution in Postgres.** Resolution, the crosswalk and the graph queries are SQL against the `judgments` and `citations` tables. This needs no in-memory index of the metadata.
- **Run order.** The run has five steps:
  1. Parse all Judgments and save the Citations.
  2. Resolve by `string` and `parallel`.
  3. Build the crosswalk from Parallel citation groups that hold a resolved string.
  4. Resolve by `crosswalk`, then by `name`.
  5. Copy each Resolution to the `supra` and `short_name` Citations that link to it, then write Treatments.

  The crosswalk must come after the `string` step and before the per-Judgment `crosswalk` step, because it needs the whole corpus.
- **Port.** Port `legal_rules.py`, `06_citations.py` and `07_treatment.py` from the data gate, test-first. Keep their parsing forms, OCR repairs, own-citation exclusion, party normalisation, Parallel citation grouping and negation rules. The crosswalk, Supra mentions, Short names, Generic parties, third-case and `multi_case` rules, and `neutral` rows are new.
- **Schema (new migration).** It extends the PRD's `citations` and `treatments` tables:
  - `citations`: citing Judgment, cited Judgment (NULL when Unresolved), raw text, Citation category, resolution method (`string | parallel | crosswalk | name | supra | short_name`, or NULL), an ambiguity mark with candidate count, Opinion number, Pinpoint paragraph number (NULL in the unnumbered block), start and end offsets in the cleaned text, Parallel citation group, case name as written, cited paragraph text and author text as written, the earlier Citation a Supra mention or Short name refers to, Snapshot, extractor version.
  - `treatments`: Citation, label, source (`pattern | decision_model | human`), probability (NULL for patterns), model or extractor version, Treatment sentence offsets. A `multi_case` candidate has no row; it is counted in the report from the parsing output.
  - `crosswalk`: SCC or AIR string (normalised), Judgment, number of chains that agree, Snapshot. Dropped conflicts go in the report, not in the table.
  - Citation context is not stored as text. The offsets and the cleaned text file give it, as for paragraphs (migration 0005).
  - Index the cited Judgment and the citing Judgment for the graph queries.
- **Graph query contract.**
  - `get_citations(id, direction, as_of_date)`: the direction is `out` or `in`. For `in`, only Citing Judgments with a Decision date on or before `as_of_date` count. Results are grouped by Citing or Cited Judgment, with each Citation's place and method.
  - `get_treatment(id, as_of_date)`: returns the Treatments of a case by later Citing Judgments under the same date rule, each with its label, source, Treatment sentence and Citing Judgment. With no non-`neutral` Treatment, the result is `unknown`.
  - Both are package functions over a Postgres connection. The Day 9 MCP server wraps them.
- **Treatment signal words** come from PRD §5. Negation, objection or plea, third-case, table-row and repeat filters run before labelling. `multi_case` means more than one distinct case (after Supra and Short name linking) in one Treatment sentence.
- **Generic party list** is a fixed list in code, with tests. Extend it only through a test.
- **Rebuild, not update.** For each Judgment, delete its Citations and Treatments and insert new ones in one transaction. The crosswalk is rebuilt in full on each run.
- **Errors.** A Judgment that fails to parse is logged with its error and counted in the report. The run goes on.

## Testing Decisions

- **Good tests check behaviour at a seam, not internals.** A test gives a Judgment's text, or a fixture corpus, and checks the Citations, Resolutions, Treatments, query results or report. It does not check private helpers, regexes or SQL text.
- **Seam 1: pure parsing, golden tests.** About 10 committed Judgments in the package's golden folder, with expected Citations hand-checked by the agent. The expected Citations are kept as a committed expected-output file per Judgment. Pick Judgments that cover:
  - a Parallel citation chain;
  - an SCC-only citation;
  - a Supra mention and a Short name;
  - a Generic party;
  - a High Court and a foreign citation;
  - a multi-Opinion Judgment (`2023_16_1209_1524`);
  - an `ocr` Judgment with damaged strings;
  - one true `overruled` sentence, one negated "not overruled", one third-case sentence and one `multi_case` sentence.

  Reuse existing golden texts where they fit. Prior art: the package's `test_structure.py` and `test_clean.py`.
- **Seam 2: Postgres, end to end.** Run `cite` on the fixture corpus in a test container. The fixture metadata must hold the cited cases, so that each method can be shown working. Check:
  - one Resolution by each method;
  - a crosswalk conflict that is dropped;
  - an Ambiguous citation;
  - the `name` date guard;
  - `neutral` rows for every Resolved Citation;
  - an identical result after a second run;
  - `get_citations` both ways and `get_treatment` with an `as_of_date` before and after a Treatment;
  - `unknown` for a case with no Treatment;
  - both reports.

  Prior art: `tests/integration/test_corpus_run.py` and its fixture corpus.
- **Tests come first** (TDD) for each ticket, as on Days 1–2.
- **No live bucket or network** in these tests.

## Out of Scope

- Headnote labels and `Case Law Reference` tables (ticket 11, with its own `source: headnote`).
- Linking a cited paragraph or author to an Opinion of the Cited Judgment.
- Phrases that do not name a case ("the said judgment", "that case").
- Decision-model Treatment labels and the 200-sentence manual audit (Day 8).
- Validity rules (`good`, `caution`, `overruled`, `unknown`) and bench-size reasoning (Days 10–11).
- The MCP server and date enforcement in it (Day 9).
- Downloading text for Reporter years before 2015.
- High Court Judgments.

## Further Notes

- The data gate measured 90.3% extraction and 61.4% Resolution on 200 Judgments from all decades. The 2015–2026 corpus should resolve better, because Resolution was 70–75% in the 2010s and 2020s. Report what is measured, by decade, and do not tune on the reported numbers.
- Treatment counts are expected to be lower than the gate's 7,375 sentences, because of the strict rules in ADR-0004. This is deliberate.
- The gate found 5 wrong of 373 string matches checked against a stated name, mostly from OCR. No correction is planned on Day 3. The Day 3 report states this limit.
