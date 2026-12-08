# 14: Reranking and graph expansion

**What to build:** Graph expansion and reranking in `search_judgments`. See the [spec](../spec.md), stories 38–39.

**Blocked by:** 13

**Status:** ready-for-agent

- [x] Expansion takes the top 10 Judgments after fusion and adds Judgments linked to them in both directions, decided strictly before `as_of_date`. Each is scored by how many of the top 10 link to it. The best 20 join the pool.
- [x] The reranker (`bge-reranker-v2-m3`) gets the top 50 Judgments, at most 3 chunks each, at most 512 tokens a pair. The best chunk score ranks the Judgment.
- [x] The reranker uses the device rule from ticket 10 and sits behind an interface.
- [x] Each stage records its time, for the latency section in ticket 15.
- [x] Tests come first. An expansion test proves that a later Judgment is never added. The reranker test uses a fake model.
