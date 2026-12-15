# Agent instructions

## Agent skills

### Issue tracker

Local markdown: issues live as files in `.scratch/<feature>/`. See `docs/agents/issue-tracker.md`.

### Triage labels

Default five labels: needs-triage, needs-info, ready-for-agent, ready-for-human, wontfix. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.

## Commits

Author every commit in this repo as `rjdiips <rjdiips@gmail.com>` (set in the repo's local git config). Each commit message names only that author. Leave out any AI attribution: no `Co-Authored-By` trailer, no "Generated with" line, in commits and PR descriptions alike.

## Shared server disk

The server's `/` disk is a slow spinning disk that everyone shares. Keep disk I/O low:

- Check `cat /proc/pressure/io` before heavy work. If `avg10` is above ~20, wait or scale the job down.
- Log at INFO or WARN. Never leave DEBUG logging or full dumps running.
- Retries back off (exponential). No tight retry loops.
- Run indexers, re-embeds and batch jobs hourly or off-hours, never every few minutes.
- Stop containers that crash-loop or that you no longer use.
- Before a big job (image build, model download, re-index, full-corpus run), stop and ask the user, who posts it to the team first.
