---
Status: accepted
---

# Treatment is the Citing Judgment's own act; sentences that name several cases get no label

A pattern Treatment label states only what the Citing Judgment itself does with the Cited Judgment. A sentence that reports what another case did, such as "X was overruled in Y", gives X no `overruled` label on that Citation. A Treatment sentence that names more than one distinct case gets no label. We record it as a `multi_case` candidate and count it in the report. We give up recall to reach the PRD goal of ≥ 90% precision for `overruled`. In the data gate, the basic pattern was only 54% precise.

## Considered Options

- **Label every case named near a treatment word.** Rejected: "Following A, we hold that B is overruled" would label A as overruled.
- **Label the case nearest to the treatment word.** Rejected: word order in Indian Judgments does not reliably put the treated case next to the word, and the rule cannot be checked without hand labels.

## Consequences

- There are fewer `overruled` labels than the raw count of the word "overruled" suggests. This is deliberate.
- "Y overruled X" is still found from Y's own Citations to X, because Y is in the corpus. Validity rules must use that edge, not third-case reports.
- The Day 8 decision model can try to label `multi_case` sentences. Its results are measured against this strict definition.
