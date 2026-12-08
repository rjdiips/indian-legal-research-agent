# 04: Masking core

**What to build:** A pure function in `src/legal_agent/eval/masking.py`. It takes a paragraph's text, the Citation spans in it and the Gold Judgments' party names and citation strings. It returns the query, or the reason to drop the case. See the [spec](../spec.md), stories 12–18.

**Blocked by:** none

**Status:** ready-for-agent

- [x] Every span becomes `[CITATION]`. Markers joined only by spaces or punctuation (`:`, `=`, `;`, `,`, `and`) merge into one.
- [x] A Gold party name (not a Generic party) left in the query gives `leak_name`. Use the package's `norm_party` and `is_generic`.
- [x] A Gold citation string left in the query gives `leak_citation`.
- [x] Fewer than 25 words after masking gives `too_short`.
- [x] Pinpoint text after a string (`para 1159, per Sikri CJ`) is kept.
- [x] The PRD §11 property test passes with `hypothesis`: no kept query holds a Gold party name or a Gold citation string.
- [x] Tests come first, at the pure seam. No database.
