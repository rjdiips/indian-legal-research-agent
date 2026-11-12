"""Pattern-based Treatment silver labels (Day 4).

`treatment_sentences` is pure. It finds each signal word from PRD §5 in a Judgment's cleaned text,
takes the sentence around it, and labels the sentence with what the Citing Judgment itself does
(ADR-0004). The sentence finder and the abbreviation list are ported from the data gate's
`legal_rules.py` (`treatment_hits`, `ABBRV`), with offsets kept.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from indian_sc_judgments_mcp.citations.extract import Citation, _containing, name_key
from indian_sc_judgments_mcp.corpus.parse import Paragraph

# PRD §5 signal words, with the verb forms (`we overrule`, `we follow`) the gate missed. Not `doubt`,
# `follows` or `following`: mostly other senses (`no doubt`, `it follows that`, `the following`).
# Forms of listed signals, not new signals: `affirm`/`affirms`/`affirming` of "affirmed", `rely on` of
# "relied upon", `distinguishable` of "distinguished", and `refer(red) ... larger Bench(es)` of
# "referred to a larger Bench".
_SIGNALS = {
    "overruled": r"\bover-?\s?rul(?:e|es|ed|ing)\b|\bno longer good law\b",
    "doubted": r"\bdoubt(?:ed|ing)\b|\brefer(?:s|red|ring)?\b[^.;]{0,80}?\blarger\s+Bench(?:es)?\b",
    "distinguished": r"\bdistinguish(?:ed|es|ing|able)?\b(?!\s+between)|\bnot applicable on facts\b",
    "followed": r"\bfollow(?:ed)?\b|\brel(?:ied|y|ying|ies)\s+(?:up)?on\b|\baffirm(?:ed|s|ing)?\b",
}
_SIGNAL = re.compile("|".join(f"(?P<{label}>{rx})" for label, rx in _SIGNALS.items()), re.I)

# From the gate: an abbreviation just before a full stop, so the stop ends no sentence.
_ABBRV = re.compile(
    r"(?:\b[A-Z]|\bv|\bvs|\bVs|\bNo|\bNos|\bOrs|\bAnr|\bLtd|\bCo|\bJ|\bJJ|\bC\.J|\bMr|\bMrs|\bDr|\bArt|\bArts|\bS"
    r"|\bSs|\bSec|\bVol|\bp|\bpp|\bPara|\bCorpn|\bCorp|\bPvt|\bBros|\bSupp|\bSuppl|\bSCR|\bR|\bAIR|\bS\.C"
    r"|\bS\.C\.R|\bS\.C\.C|\bA\.C|\bK\.B|\bQ\.B|\be\.g|\bi\.e|\bviz|\bcf|\bCf|\bAll|\bCal|\bBom|\bMad)\.$"
)
# From the gate's `NEG`: a negation just before a signal (`not overruled`, `need not be doubted`).
_NEGATED = re.compile(
    r"(?:\b(?:not|never|neither|nor|without|hardly|cannot)\b(?:(?!\b(?:only|merely)\b)[^.;]){0,40}"
    r"|n['’]t\s+(?:\w+\s+){0,3}|\bno\s+(?:\w+\s+){0,2})$",
    re.I,
)
# What another court or a party did (ADR-0004). A signal is the Court's own act only when `we` is in the
# sentence or the signal is in the present passive (`is overruled`, `is distinguishable`); `by` or `in`
# right after it names someone else who acted (`overruled by this Court in`, `relied on by counsel`).
_FIRST_PERSON = re.compile(r"\bwe\b", re.I)
_PRESENT = re.compile(r"\b(?:is|are|be|being|stands?|hereby)\s+(?:\w+\s+)?$", re.I)
_AGENT = re.compile(r",?\s+(?:by|in)\b(?!\s+us\b)", re.I)
# From the gate: an overruled objection, plea or contention, and a party's request (`urged us to overrule`).
_PLEA = r"(?:objection|plea|contention|argument|submission|prayer|request)s?"
_PLEA_BEFORE = re.compile(
    rf"\b(?:{_PLEA}|urg(?:e|es|ed|ing)|invit(?:e|es|ed|ing)|pray(?:s|ed)?|submit(?:s|ted)?|contend(?:s|ed)?"
    rf"|argu(?:e|es|ed))\b[^.;]{{0,60}}$",
    re.I,
)
_PLEA_AFTER = re.compile(rf"\s+(?:\w+\s+){{0,2}}{_PLEA}\b", re.I)
# Editorial text inside the body: a `Case Law Reference` row (`[2013] 6 SCR 453 relied on para 4`) and a
# dashed label (`(2020) 8 SCC 129 – followed.`). Headnotes lie outside the paragraphs.
# Why: the rows are spec story 37 ("as in the gate"); the dashed label is the editor's, not the Court's,
# act (ADR-0004), and PRD §5 makes such headnote labels a separate signal (ticket 11).
_ROW_BEFORE = re.compile(r"\d\s*$")
_ROW_AFTER = re.compile(r"\s*Paras?\b", re.I)
_DASH_BEFORE = re.compile(r"[-–—]\s*$")
_NEXT = re.compile(r"$|\n|[ \t]+[A-Z\"“(]")  # what follows a full stop that ends a sentence
_REACH = 500  # the farthest a sentence boundary is looked for, either side of the signal


@dataclass(frozen=True)
class TreatmentSentence:
    start: int  # offsets of the sentence in the cleaned text
    end: int
    label: str  # followed | distinguished | doubted | overruled | multi_case
    citations: tuple[int, ...]  # indexes in `Parsed.citations` of the Citations inside the sentence


def _sentence(text: str, s: int, e: int) -> tuple[int, int]:
    """The sentence around a signal at text[s:e]. A paragraph break also ends a sentence."""
    a = s
    while a > 0 and s - a < _REACH and text[a - 1] != "\n":
        if text[a - 1] in ".?!" and text[a].isspace() and not _ABBRV.search(text, max(0, a - 8), a):
            break
        a -= 1
    b = e
    while b < len(text) and b - e < _REACH and text[b] != "\n":
        if text[b] in ".?!" and _NEXT.match(text, b + 1) and not _ABBRV.search(text, max(0, b - 7), b + 1):
            b += 1
            break
        b += 1
    while a < b and text[a].isspace():
        a += 1
    return a, b


def _reported(text: str, a: int, b: int, m: re.Match) -> bool:
    """The signal reports what another court or a party did."""
    if _AGENT.match(text, m.end()):
        return True
    if _FIRST_PERSON.search(text, a, b):
        return False
    return m[0].split()[0].lower().endswith("ing") or not _PRESENT.search(text, a, m.start())


def _plea(text: str, a: int, m: re.Match) -> bool:
    return bool(_PLEA_BEFORE.search(text, a, m.start()) or _PLEA_AFTER.match(text, m.end()))


def _editorial(text: str, m: re.Match) -> bool:
    before = text[max(0, m.start() - 40) : m.start()]
    return bool(
        _DASH_BEFORE.search(before) or (_ROW_BEFORE.search(before) and _ROW_AFTER.match(text, m.end()))
    )


def _quoted(text: str, s: int) -> bool:
    """The offset is inside a quotation opened earlier in its paragraph. Quoted words are another
    court's or a party's, not the Citing Judgment's own act (ADR-0004)."""
    line = text[text.rfind("\n", 0, s) + 1 : s]
    return line.count("“") > line.count("”") or line.count('"') % 2 == 1


def treatment_sentences(
    text: str, citations: list[Citation], paragraphs: list[Paragraph]
) -> list[TreatmentSentence]:
    """Treatment sentences in text order, one per sentence."""
    found: dict[tuple[int, int], set[str]] = {}
    for m in _SIGNAL.finditer(text):
        a, b = _sentence(text, *m.span())
        if _NEGATED.search(text, a, m.start()) or _plea(text, a, m) or _reported(text, a, b, m):
            continue
        if _quoted(text, m.start()) or _editorial(text, m) or not _containing(paragraphs, m.start()):
            continue
        found.setdefault((a, b), set()).add(m.lastgroup)
    out, seen = [], set()
    for (a, b), labels in sorted(found.items()):
        key = re.sub(r"\W+", " ", text[a:b].lower()).strip()  # the gate's repeat filter
        if key in seen:
            continue
        seen.add(key)
        inside = tuple(i for i, c in enumerate(citations) if a <= c.start and c.end <= b)
        label = next(label for label in _SIGNALS if label in labels)  # the strongest signal wins
        if len({_case(citations, i) for i in inside}) > 1:
            label = "multi_case"
        out.append(TreatmentSentence(a, b, label, inside))
    return out


def _case(citations: list[Citation], i: int) -> object:
    """What identifies the case a Citation names: its case name's `name_key`, else its Parallel citation
    group. A linked Supra mention or Short name names the case of the Citation it refers to."""
    c = citations[i]
    if c.refers_to is not None:
        i, c = c.refers_to, citations[c.refers_to]
    elif c.matches is not None:
        return ("mention", c.raw)  # links to no single earlier case
    if c.case_name and (key := name_key(c.case_name)):
        return key
    return ("group", c.group) if c.group else ("citation", i)


def by_citation(sentences: list[TreatmentSentence]) -> dict[int, TreatmentSentence]:
    """The labelled Treatment sentence of each Citation inside one; the strongest label wins. A
    `multi_case` sentence labels none of its Citations."""
    rank = list(_SIGNALS)
    out: dict[int, TreatmentSentence] = {}
    for t in sentences:
        if t.label == "multi_case":
            continue
        for i in t.citations:
            if i not in out or rank.index(t.label) < rank.index(out[i].label):
                out[i] = t
    return out
