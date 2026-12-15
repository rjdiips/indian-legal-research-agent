# Moving the work off the shared server

Written 2026-12-10. The code also stays on the shared GPU server, so Claude can review it after a `git pull`.

## Three machines, three jobs

| Machine | Role | Holds |
|---|---|---|
| **Work laptop** (i7-1165G7, 16 GB, no GPU) | Write code, run the tests | Code only (a small data slice is optional) |
| **Personal laptop** (Ryzen 8845HS, 32 GB, RTX 4060 8 GB), at home | Data and compute: database, rebuild, `embed`, reports | Code, tars, database (~100 GB) |
| **Shared GPU server** | Claude's reviews | Code (pulled). No new heavy jobs. |

GitHub (`rjdiips/indian-legal-research-agent`) is the only link between them. The personal laptop cannot reach the office network, so nothing goes machine to machine.

## One-time setup

1. **Server:** push `main`. Ticket 18 is done (no re-OCR). Start no more long jobs there.
2. **Work laptop:** `git clone`, `uv sync`. Run `make test`.
3. **Personal laptop:**
   1. Install WSL2 (Ubuntu), the NVIDIA driver for WSL (on Windows; do not install a Linux driver inside WSL), Docker Desktop with WSL integration on, and `uv`. Check `nvidia-smi` inside WSL. Keep about 100 GB free.
   2. Keep the repo and `data/` inside the WSL file system (for example `~/legal_agent`), not under `/mnt/c`: that path is much slower.
   3. `git clone`, `cp .env.example .env`, `uv sync --extra models` (on Linux the default `torch` wheel includes CUDA), `make db-up`, `uv run legal-agent migrate`.
   4. Run the pipeline once: `uv run legal-agent run` (downloads the tars, 22.7 GB, then extracts, cleans, cites, chunks and masks). One or two evenings.
   5. Check the Snapshot id first. The bucket changes about twice a month, so a fresh download can give a new Snapshot.
      - Same id as `0aafe374b5f2`: the new masked report must match the committed `reports/masked-0aafe374b5f2.md`. If it does not, fix that first.
      - New id: this is expected, not a bug. The counts should be close; the reports are regenerated for the new Snapshot.
      - For an exact copy instead, `rsync` the tars from the server (see Fallback) before running.
4. **First test on the personal laptop (under an hour):** embed 1,000 chunks on the GPU and run the CPU/GPU parity check. Record the speed in ticket 16. It replaces the estimate below.

## Day to day

1. **At work:** write code, run tests, push.
2. **At home, evening:** `git pull`, start the heavy job, leave it running overnight. Jobs resume safely after a stop (`embed` resume).
3. **Morning:** commit and push the report and the ticket notes from the personal laptop.
4. **At work:** `git pull`. For a review, `git pull` on the server and ask Claude.

Edit in one place at a time, and push straight away. For data checks, Claude writes a script; run it at home and paste the output back.

## Expected speeds on the personal laptop (estimates, to be measured)

- `embed`, bge-m3 fp16 on the RTX 4060: about 40–80 chunks a second, so all 939,153 chunks in about 3–6 hours.
- No re-OCR is planned (ticket 18, 2026-12-10): the existing text is kept.

## Cautions

- Long runs on a laptop make heat. Keep it plugged in and ventilated; run in overnight chunks.
- If this project counts as work, check that it may run on a personal device.
- Each heavy result now comes back the next day.
