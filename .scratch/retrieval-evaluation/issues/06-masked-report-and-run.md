# 06: Masked-case report, and `mask` in `run`

**What to build:** The report `reports/masked-<snapshot_id[:12]>.md`, and a call to `mask` from `legal-agent run` after `cite`. See the [spec](../spec.md), story 22.

**Blocked by:** 05

**Status:** ready-for-agent

- [x] The report gives all the counts in story 22, and 5 sample cases chosen by stable hash, each with its query and the titles of its Gold Judgments.
- [x] The report holds no timestamps. Two runs on one Snapshot give the same file.
- [x] `legal-agent run` builds the set and writes the report.
- [x] Tests come first, at the Postgres seam, on the fixture corpus.
