"""Citation string extraction (Day 3): the pure parsing core.

`parse_judgment` takes one Judgment's cleaned text, Opinions and paragraphs and returns its
Citations, each with its place (Opinion, Pinpoint paragraph, offsets) and Citation category. It
uses no database. The reporter forms are ported from the data gate's `legal_rules.py`; `_FORMS`
keeps the gate's order, because the first form to claim a span wins.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

from indian_sc_judgments_mcp.corpus.parse import Opinion, Paragraph

# Building blocks, verbatim from the gate except `SUP`, which also reads `SUPP.`.
Y = r"[12][0-9IlOS]{3}"  # year; OCR digits repaired by _fix
OB = r"[\[\(\{\|]\s*"
CB = r"\s*[\]\)\}\|jJlI1]"
V = r"(?:\d{1,3}|[IilL]{1,3}|[Il1][O0])"  # volume; OCR I/l for 1
SC_R = r"[Ss]\s?\.?\s?[CcOo0]\s?\.?\s?[Rr]\.?"
LEAD = r"(?<!\d)(?:\d{1,3}(?=(?:19|20)\d\d\b))?"
PG = r"(\d{1,4}|I)\b"
MG = r"(?:[A-H]\s){0,2}"  # margin letters between parts
SUP = r"[Ss][Uu][Pp][a-zA-Z]*\.?"
P = r"(\d{1,4})\b"

_YEAR = re.compile(r"(?:19|20)\d\d$|18\d\d$")


@dataclass(frozen=True)
class Citation:
    raw: str  # text[start:end], as written
    start: int  # offsets into the cleaned text
    end: int
    opinion: int
    paragraph: int | None  # Pinpoint number; None outside a numbered paragraph
    category: str  # supreme_court | high_court | foreign | unknown
    reporter: str  # SCR, INSC, ...
    canon: str  # the normalised string: `[2013] 6 SCR 453`, `2022 INSC 853`
    year: int | None
    supp: bool
    volume: int | None
    page: int | None


@dataclass(frozen=True)
class Parsed:
    citations: list[Citation]


@dataclass(frozen=True)
class _Parts:
    reporter: str
    canon: str
    year: int | None
    supp: bool = False
    volume: int | None = None
    page: int | None = None


def _fix(s: str) -> str:
    """OCR letters for digits in a year or volume."""
    return s.translate(str.maketrans("IliLOS", "111105"))


def _insc(g: tuple) -> _Parts:
    y, n = _fix(g[0]), int(g[1])
    return _Parts("INSC", f"{y} INSC {n}", int(y), page=n)


def _scr(g: tuple) -> _Parts | None:
    y, vol, supp, page = _fix(g[0]), g[1] or g[3], bool(g[2]), 1 if g[4] == "I" else int(g[4])
    vol = _fix(vol) if vol else None
    if not _YEAR.match(y) or (vol and len(vol) > 2):
        return None
    volume = int(vol) if vol else None
    canon = f"[{y}] {'Supp. ' if supp else ''}{f'{volume} ' if volume else ''}SCR {page}"
    return _Parts("SCR", canon, int(y), supp, volume, page)


def _scr_glued(g: tuple) -> _Parts | None:
    """`[196112 S.C.R. 537`: OCR read `]` as `1` and glued it to the volume."""
    y, vol, page = _fix(g[0]), _fix(g[1]), int(g[2])
    if len(vol) > 2:
        return None
    return _Parts("SCR", f"[{y}] {int(vol)} SCR {page}", int(y), volume=int(vol), page=page)


_FORMS: list[tuple[re.Pattern[str], Callable[[tuple], _Parts | None]]] = [
    (re.compile(rf"\b({Y})\s+INSC\s+{P}"), _insc),
    (
        re.compile(
            rf"{LEAD}(?:{OB})?({Y})(?:{CB})?\s*{MG}(?:\(?({V})\)?\s*)?({SUP}\s*)?(?:\(?({V})\)?\s*)?{SC_R}\s*{MG}{PG}"
        ),
        _scr,
    ),
    (re.compile(rf"(?:{OB})({Y})({V})\s*{SC_R}\s*{P}"), _scr_glued),
]

_SUPREME_COURT = {"SCR", "INSC"}


def _category(parts: _Parts) -> str:
    return "supreme_court" if parts.reporter in _SUPREME_COURT else "unknown"


def _containing(spans: list, offset: int):
    return next((s for s in spans if s.start <= offset < s.end), None)


def parse_judgment(text: str, opinions: list[Opinion], paragraphs: list[Paragraph]) -> Parsed:
    found: list[tuple[int, int, _Parts]] = []
    for rx, read in _FORMS:
        for m in rx.finditer(text):
            s, e = m.span()
            if any(s < b and a < e for a, b, _ in found):
                continue
            if parts := read(m.groups()):
                found.append((s, e, parts))
    citations = []
    for s, e, parts in sorted(found, key=lambda f: f[0]):
        para = _containing(paragraphs, s)
        opinion = _containing(opinions, s)
        citations.append(
            Citation(
                raw=text[s:e],
                start=s,
                end=e,
                opinion=opinion.number if opinion else 1,
                paragraph=para.number if para else None,
                category=_category(parts),
                reporter=parts.reporter,
                canon=parts.canon,
                year=parts.year,
                supp=parts.supp,
                volume=parts.volume,
                page=parts.page,
            )
        )
    return Parsed(citations)
