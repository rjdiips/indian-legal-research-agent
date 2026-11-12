# 04: Crosswalk and `crosswalk` resolution

**What to build:** After the `string` and `parallel` steps, `cite` builds a crosswalk over the whole corpus. The crosswalk maps each normalised SCC or AIR string to a Judgment, using every Parallel citation group that holds a resolved string. When chains disagree on the Judgment for a string, the entry is dropped and counted. Then a standalone SCC or AIR string in any Judgment resolves by `crosswalk`. See the [spec](../spec.md).

This step needs the whole corpus, so it runs after `parallel` for all Judgments and before `crosswalk` for any Judgment.

**Blocked by:** 03

**Status:** ready-for-agent

- [ ] A new migration adds the `crosswalk` table (string, Judgment, number of chains that agree, Snapshot).
- [ ] In the Postgres test, an SCC string seen in a chain in Judgment A resolves by `crosswalk` when it stands alone in Judgment B.
- [ ] A string that two chains map to different Judgments is not in the crosswalk. The run records the dropped count.
- [ ] Each run rebuilds the crosswalk in full.
- [ ] `crosswalk` is tried only after `string` and `parallel`.
- [ ] Tests come first, at the Postgres seam.
