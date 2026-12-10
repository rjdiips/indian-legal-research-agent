# 19: Final retrieval comparison, on the full corpus

**What to build:** Nothing new. When `embed` has finished for the whole corpus, run `retrieval-eval` again and commit the report. See the [spec](../spec.md), stories 43–45. Ticket 18 decides first whether the older text is re-OCR'd; if the owner chooses a re-OCR, its pipeline ticket, then `chunk`, `mask` and `embed` on the new text, come before this run.

**Blocked by:** 16, 18

**Status:** ready-for-agent

### Shared server disk (AGENTS.md, owner 2026-12-10)

The server's `/` disk is a slow spinning disk that everyone shares. Every big job in this ticket (the full-corpus `embed`, any re-OCR, `chunk` or `mask` rerun, and any index rebuild) follows these rules:

- [ ] Before each big job, check `cat /proc/pressure/io`. If `avg10` is above ~20, wait or scale the job down (fewer threads, smaller pages).
- [ ] Stop and ask the owner before starting each big job, so that the owner can post it to the team first. Say what the job is, its expected time and its disk use.
- [ ] Run long jobs off-hours where possible. Log at INFO or WARN, never DEBUG. Retries back off exponentially; no tight retry loops.
- [ ] Remove temporary files (page images, exports) when the job ends, and stop any container that this ticket started and no longer uses.

### The run

- [ ] `embed` has finished for every Judgment with text.
- [ ] `reports/retrieval-<snapshot_id[:12]>.md` is committed for the full set, with every decade.
- [ ] Record under `## Comments`: the headline numbers from 1990 on, the reranking gain with its interval, whether hybrid beat both single methods, and the disk use against the spec's estimate.
