"""Headnote labels (ticket 11): the editor's labels after a list of cases.

`headnote_labels` is pure. A headnote label has one of two forms:
- a dashed suffix after a list of cases: `... (2005) 2 SCC 479 – overruled.`;
- a row of a `Case Law Reference` table: `[2013] 6 SCR 453 relied on Para 4`.

The editor of the reporter writes these labels. The Citing Judgment does not (ADR-0004). PRD §5 and §10
make them a separate signal, with their own `source`.
`patterns.py` skips the same text with similar rules. These rules also read `Para4`, and `referred to.`
with `Para 3` on the next line. The pattern rules stay as they are (ticket 11).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from indian_sc_judgments_mcp.citations.extract import Citation
from indian_sc_judgments_mcp.treatment.patterns import _case

# The label map of ticket 11. `referred to a larger Bench` comes before `referred to`.
# `outcome` is not a label. It is an appeal outcome for the decision under appeal, not a Treatment of a
# precedent. It ends a list, and the run counts it.
_WORDS = {
    "overruled": r"overruled",
    "doubted": r"doubted|referred\s+to\s+(?:a\s+)?larger\s+Bench(?:es)?",
    "distinguished": r"distinguished",
    "followed": r"relied\s+(?:up)?on|followed|approved",
    "neutral": r"referred\s+to|cited",
    "outcome": r"affirmed|reversed|set\s+aside|modified",
}
_WORD = re.compile("|".join(rf"\b(?P<{label}>{rx})\b" for label, rx in _WORDS.items()), re.I)
_DASH_BEFORE = re.compile(r"(?<![A-Za-z])[-–—]\s*$")  # a hyphenated word (`above-cited`) has no label
_ROW_BEFORE = re.compile(r"\d\s+$")
_ROW_AFTER = re.compile(r"\.?\s*Paras?(?![a-z])", re.I)
_LAST = re.compile(r"[\s,;:]*")  # between the last case of a list and its label
# Between two Citations of one list: a separator, or text with a `;` and no full stop, bracket, line
# break or dash. Example: `; In re Special Reference 1 of 1964 [1965] 1 SCR 413`, where the name is no
# Citation.
_JOIN = re.compile(r"[\s,:=&]*(?:and\s*)?|[^.\[\]\n–—]*;[^.\[\]\n–—]*")


@dataclass(frozen=True)
class HeadnoteLabel:
    start: int  # offsets of the label text in the cleaned text, with its dash
    end: int
    label: str | None  # one of `citations.LABELS`; None for an appeal outcome
    cases: tuple[tuple[int, ...], ...]  # for each case in the list, its Citations (indexes or ids)


def headnote_labels(text: str, citations: list[Citation]) -> list[HeadnoteLabel]:
    """Headnote labels in text order. A label applies to every case of the list before it. The list goes
    back to the previous label. A label with no case right before it is left out."""
    out, previous_end = [], 0
    for m in _WORD.finditer(text):
        before = text[max(0, m.start() - 40) : m.start()]
        if dash := _DASH_BEFORE.search(before):
            start, row = m.start() - len(dash[0]), False
        elif _ROW_BEFORE.search(before) and _ROW_AFTER.match(text, m.end()):
            start, row = m.start(), True
        else:
            continue
        listed = _list(text, citations, previous_end, start)
        previous_end = m.end()
        cases: dict[object, list[int]] = {}
        for i in listed:
            cases.setdefault(_case(citations, i), []).append(i)
        # A table row labels one case. Several cases before a row label mean the table columns came out
        # of order, so the label cannot be matched to its case.
        if cases and not (row and len(cases) > 1):
            label = None if m.lastgroup == "outcome" else m.lastgroup
            out.append(HeadnoteLabel(start, m.end(), label, tuple(tuple(c) for c in cases.values())))
    return out


def _list(text: str, citations: list[Citation], previous_end: int, at: int) -> list[int]:
    """The indexes of the Citations in the list that ends at `at`. The list starts at `previous_end` or
    later."""
    before = [i for i, c in enumerate(citations) if previous_end <= c.start and c.end <= at]
    if not before or not _LAST.fullmatch(text, citations[before[-1]].end, at):
        return []
    n = len(before) - 1
    while n and _JOIN.fullmatch(text, citations[before[n - 1]].end, citations[before[n]].start):
        n -= 1
    return before[n:]
