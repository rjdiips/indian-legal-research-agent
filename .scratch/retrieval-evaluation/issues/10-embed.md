# 10: `legal-agent embed`

**What to build:** The `embed` command: `bge-m3` dense vectors as `halfvec(1024)`, resumable, newest first, with the device rule, the CPU/GPU check, the disk guard, and the HNSW index built at the end of the first complete run. See the [spec](../spec.md), stories 28–31, and *Implementation Decisions* ("GPU use").

**Blocked by:** 07, 02

**Status:** ready-for-agent

- [ ] Newest Judgments first. Commit after each batch. Skip chunks that already have a vector for the current model and `chunker_version`. A stop at any point loses at most one batch.
- [ ] The device rule: GPU when at least 3 GB is free, batches of 8 at 512 tokens; on out-of-memory, halve the batch, then continue on CPU. CPU at `nice` on 16 threads. `--device cpu|cuda` overrides it.
- [ ] Before the first run on a device: 100 chunks embedded on CPU and GPU differ in cosine score by less than 0.001, or the command stops.
- [ ] The disk guard from ticket 02 is checked before each batch.
- [ ] It never starts, stops or reconfigures another process.
- [ ] Progress shows chunks done, chunks left, chunks a second and the device.
- [ ] The model sits behind an interface. Tests use a fake model. Tests come first.
