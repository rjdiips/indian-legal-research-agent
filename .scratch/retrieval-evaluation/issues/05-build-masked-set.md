# 05: Build the Masked cases in Postgres

**What to build:** Migration `0013_masked_cases.sql` and the `legal-agent mask` command. The command selects the candidate paragraphs, masks them with the core from ticket 04 and saves the Masked cases. See the [spec](../spec.md), stories 5–11 and 19–21, and the schema in *Implementation Decisions*.

**Blocked by:** 04

**Status:** ready-for-agent

- [x] One case for each numbered Pinpoint paragraph with at least one usable Gold Judgment. The unnumbered block gives no case.
- [x] The Gold set holds every distinct Resolved Cited Judgment of the paragraph that has text and was decided strictly before `as_of_date`.
- [x] Missing dates (`no_date`) and Cited Judgments that are not earlier (`cited_not_earlier`) are left out and counted.
- [x] `case_id` is the hash of `citing_path`, Opinion and paragraph number. It is the same after a rerun.
- [x] A rerun deletes and inserts the Snapshot's cases in one transaction, and gives the same rows.
- [x] The run returns the drop counts by reason, for the report in ticket 06.
- [x] Tests come first, at the Postgres seam, on the fixture corpus. Add a fixture Judgment with text if one is needed for a Gold Judgment.
