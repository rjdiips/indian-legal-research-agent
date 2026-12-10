# Moving the work to the laptop

Written 2026-12-10. The code stays on the shared GPU server too, so Claude can review it after a `git pull`.

## Plan

1. **Push the code.** On the server, commit the pending edits and push `main` to GitHub (`rjdiips/indian-legal-research-agent`).
2. **Finish ticket 18's Tesseract parse on the server.** Commit its report, then start no more long jobs there.
3. **Set up the laptop.** `git clone`, `uv sync`, `docker compose up`. On Windows, use WSL2. Keep about 80 GB of disk free.
4. **Rebuild the data on the laptop.** Download the corpus tars from the public source, then run the pipeline (load, clean, cite, chunk, mask). Nothing large leaves the shared server.
5. **Check the rebuild.** The new masked report must match the committed `reports/masked-0aafe374b5f2.md`. If it does not, fix that first.
6. **Run the heavy jobs on the laptop GPU.** Ticket 16's `embed`, ticket 18's vision-model parse, and later the full corpus.

## Day to day

- Work and push from the laptop. Edit in one place at a time.
- For a review, `git pull` on the server and ask Claude.
- For data checks, Claude writes a script; run it on the laptop and paste the output back.

## Fallback

If the public download is slow or blocked, copy from the server over SSH at low disk priority, after posting the job to the team:

```
rsync -avP --rsync-path="ionice -c3 nice rsync" \
  <user>@<server>:/apps/rajdeep_workspace/legal_agent/<file-or-folder> ./
```
