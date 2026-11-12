# 03: Parallel citations and `parallel` resolution

**What to build:** `cite` groups the strings of each Parallel citation (joined by `:` or `=`) and stores the group with each Citation. Each string stays its own Citation. When one string in a group resolves by `string`, the other strings in the group resolve to the same Judgment by `parallel`. See the [spec](../spec.md).

Port the grouping from `legal_rules.py` (`parallel_groups`), test-first.

**Blocked by:** 02

**Status:** ready-for-agent

- [ ] A golden Judgment with a Parallel citation chain gives one group with each string as its own Citation.
- [ ] In the Postgres test, the SCC or AIR string in a chain with a resolved SCR string resolves by `parallel` to the same Judgment.
- [ ] A group where no string resolves by `string` stays Unresolved.
- [ ] `string` is tried before `parallel`. A string that resolves by `string` keeps that method.
- [ ] Tests come first, at both seams.
