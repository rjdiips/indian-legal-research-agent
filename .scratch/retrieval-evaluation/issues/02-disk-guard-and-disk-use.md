# 02: Disk guard and disk-use report

**What to build:** A free-space guard for long commands, and a disk-use section in the run report. See the [spec](../spec.md), stories 3–4.

**Blocked by:** none

**Status:** ready-for-agent

- [x] `ingest` and `extract-text` check free space before each tar. Below 100 GB free they stop cleanly with a clear message. The limit is a setting.
- [x] The run report (`legal-agent report`) gives the app's disk use by item: tars, raw text, cleaned text, and the size of each large Postgres table and index.
- [x] One shared function gives the disk use, so the retrieval report (ticket 15) can reuse it.
- [x] Tests come first. The guard test sets free space below the limit with a fake, not a full disk.
