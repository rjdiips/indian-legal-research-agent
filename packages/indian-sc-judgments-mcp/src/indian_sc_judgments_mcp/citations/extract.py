"""Citation string extraction (Day 3): the pure parsing core.

`parse_judgment` takes one Judgment's cleaned text, Opinions and paragraphs and returns its
Citations, each with its place (Opinion, Pinpoint paragraph, offsets), Citation category, Parallel
citation group and the cited paragraph and author written after it. It drops the Judgment's own
citation. It uses no database. The reporter forms are ported from the data gate's `legal_rules.py`;
`_FORMS` keeps the gate's order, because the first form to claim a span wins. Case names ("X v. Y")
are Citations too, and each citation string carries the case name written before it (`name_before`);
every string of a Parallel citation group carries the name written before the group's first string.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from indian_sc_judgments_mcp.corpus.clean import _citation as _own_citation
from indian_sc_judgments_mcp.corpus.parse import Opinion, Paragraph

if TYPE_CHECKING:
    from indian_sc_judgments_mcp.treatment.headnotes import HeadnoteLabel
    from indian_sc_judgments_mcp.treatment.patterns import TreatmentSentence

# Building blocks, verbatim from the gate except `SUP`, which also reads `SUPP.`, and `SC_C`,
# which captures the SCC series.
Y = r"[12][0-9IlOS]{3}"  # year; OCR digits repaired by _fix
OB = r"[\[\(\{\|]\s*"
CB = r"\s*[\]\)\}\|jJlI1]"
V = r"(?:\d{1,3}|[IilL]{1,3}|[Il1][O0])"  # volume; OCR I/l for 1
SC_R = r"[Ss]\s?\.?\s?[CcOo0]\s?\.?\s?[Rr]\.?"
SC_C = r"[Ss]\s?\.?\s?[CcOo0]\s?\.?\s?[Cc]\.?(?:\s*\((Civ|Cri|L\s?&\s?S|Tax)\))?"
LEAD = r"(?<!\d)(?:\d{1,3}(?=(?:19|20)\d\d\b))?"
PG = r"(\d{1,4}|I)\b"
MG = r"(?:[A-H]\s){0,2}"  # margin letters between parts
SUP = r"[Ss][Uu][Pp][a-zA-Z]*\.?"
P = r"(\d{1,4})\b"

_YEAR = re.compile(r"(?:19|20)\d\d$|18\d\d$")
_OLD_YEAR = re.compile(r"(?:19|20|18|17|16)\d\d$")
# Words that `AIR` and `GEN` must not read as a court or a reporter. Verbatim from the gate.
NOTREP = re.compile(
    r"^(?:"
    r"[A-Z]$|SUPP|SCR|S\.?C\.?R|SCC|Section|Sections|Art|Article|Rule|Rules|Act|Order|No|Nos"
    r"|Para|Vol|Part|Page|Pages|p|pp|Sec|S|December|January|February|March|April|May|June|July"
    r"|August|September|October|November|And|The|Of|In|At|To|By|Item|Entry|List|Schedule|Clause"
    r"|Cl|Sch|Ordinance|Regulation|Reg|Annexure|Exhibit|Ex|Dated|Dt|Appeal|Civil|Criminal|Writ"
    r"|Petition|Page|Chapter|Ch|Column|Col"
    r")\b",
    re.I,
)


@dataclass(frozen=True)
class Citation:
    raw: str  # text[start:end], as written
    start: int  # offsets into the cleaned text
    end: int
    opinion: int
    paragraph: int | None  # Pinpoint number; None outside a numbered paragraph
    category: str  # supreme_court | high_court | foreign | unknown
    reporter: str | None  # SCR, INSC, SCC, AIR, SCCOL, SCALE, JT, ILR, OTHER:<reporter>; None for a name
    canon: str | None  # the normalised string: `[2013] 6 SCR 453`, `2022 INSC 853`
    year: int | None
    supp: bool
    volume: int | None
    page: int | None
    group: int | None = None  # Parallel citation group, from 1 in text order; a lone string is a group
    case_name: str | None = None  # as written: the name itself, or the name before a string
    cited_paragraph: str | None = None  # as written after the string: `para 1159`
    cited_author: str | None = None  # as written after the string: `per Sikri CJ`
    # Supra mentions and Short names only (None on other Citations): the number of earlier cases the
    # mention matches (0 none, 2+ Ambiguous), and the index in `Parsed.citations` of the earlier
    # Citation it links to when it matches one case.
    matches: int | None = None
    refers_to: int | None = None


@dataclass(frozen=True)
class Parsed:
    citations: list[Citation]
    treatments: list[TreatmentSentence]
    headnotes: list[HeadnoteLabel]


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


def _volumed(reporter: str, g: tuple, series: str | None = None) -> _Parts | None:
    """SCR and SCC: `[2013] 6 SCR 453`, `2013 (6) SCR 453`, `[1997] 1 Suppl. SCR 434`, ..."""
    y, vol, supp, page = _fix(g[0]), g[1] or g[3], bool(g[2]), 1 if g[4] == "I" else int(g[4])
    vol = _fix(vol) if vol else None
    if not _YEAR.match(y) or (vol and len(vol) > 2) or (reporter == "SCC" and int(y) < 1969):
        return None
    volume = int(vol) if vol else None
    name = f"{reporter} ({series.replace(' ', '')})" if series else reporter
    canon = f"[{y}] {'Supp. ' if supp else ''}{f'{volume} ' if volume else ''}{name} {page}"
    return _Parts(reporter, canon, int(y), supp, volume, page)


def _scr(g: tuple) -> _Parts | None:
    return _volumed("SCR", g)


def _scc(g: tuple) -> _Parts | None:
    return _volumed("SCC", g[:4] + g[5:], g[4])


def _sec(g: tuple) -> _Parts | None:
    """`(2013) 4 sec 35`: OCR read `SCC` as `sec`."""
    return _volumed("SCC", (g[0], g[1], None, None, g[2]))


def _scr_glued(g: tuple) -> _Parts | None:
    """`[196112 S.C.R. 537`: OCR read `]` as `1` and glued it to the volume."""
    y, vol, page = _fix(g[0]), _fix(g[1]), int(g[2])
    if len(vol) > 2:
        return None
    return _Parts("SCR", f"[{y}] {int(vol)} SCR {page}", int(y), volume=int(vol), page=page)


def _sccol(g: tuple) -> _Parts:
    y = _fix(g[0])
    return _Parts("SCCOL", f"{y} SCC OnLine {g[1]} {int(g[2])}", int(y), page=int(g[2]))


def _air(g: tuple) -> _Parts | None:
    y, court = _fix(g[0]), re.sub(r"[\s.]", "", g[1])
    if not _YEAR.match(y) or NOTREP.match(court):
        return None
    return _Parts("AIR", f"AIR {y} {court} {int(g[2])}", int(y), page=int(g[2]))


def _scale(g: tuple) -> _Parts:
    y, v = _fix(g[0]), int(_fix(g[1]))
    return _Parts("SCALE", f"({y}) {v} SCALE {int(g[2])}", int(y), volume=v, page=int(g[2]))


def _jt(g: tuple) -> _Parts:
    y, v = _fix(g[0]), int(_fix(g[1]))
    return _Parts("JT", f"JT {y} ({v}) SC {int(g[2])}", int(y), volume=v, page=int(g[2]))


def _ilr(g: tuple) -> _Parts | None:
    y, rep = _fix(g[0]), re.sub(r"\s", "", g[2])
    if not _YEAR.match(y):
        return None
    vol = int(_fix(g[1])) if g[1] else None
    canon = f"ILR {y} {f'{vol} ' if vol else ''}{rep} {int(g[3])}"
    return _Parts("ILR", canon, int(y), volume=vol, page=int(g[3]))


def _ilr_no_year(g: tuple) -> _Parts:
    vol = int(_fix(g[0]))
    return _Parts("ILR", f"ILR {vol} {g[1]} {int(g[2])}", None, volume=vol, page=int(g[2]))


def _other(rep: str) -> str:
    return "OTHER:" + rep.replace(".", "").upper()


def _general(g: tuple) -> _Parts | None:
    """A year-bracket law report: `[1914] A. C. 615`, `(1980) 125 ITR 331`."""
    y, rep = _fix(g[0]), re.sub(r"\s", "", g[2])
    if not _OLD_YEAR.match(y) or NOTREP.match(rep):
        return None
    vol = int(_fix(g[1])) if g[1] else None
    canon = f"[{y}] {f'{vol} ' if vol else ''}{rep} {int(g[3])}"
    return _Parts(_other(rep), canon, int(y), volume=vol, page=int(g[3]))


def _volume_first(g: tuple) -> _Parts:
    """Volume, reporter, page: `256 U.S. 135`, `5 I.A. 178`."""
    rep = re.sub(r"\s", "", g[1])
    return _Parts(_other(rep), f"{int(g[0])} {rep} {int(g[2])}", None, volume=int(g[0]), page=int(g[2]))


_FORMS: list[tuple[re.Pattern[str], Callable[[tuple], _Parts | None]]] = [
    (re.compile(rf"\b({Y})\s*:?\s*INSC\s*:?\s*{P}"), _insc),  # colons too: `2022:INSC: 926`
    (re.compile(rf"\b({Y})\s+SCC\s+On\s?[Ll]ine\s+([A-Za-z]+)\s+{P}"), _sccol),
    (
        re.compile(
            rf"{LEAD}(?:{OB})?({Y})(?:{CB})?\s*{MG}(?:\(?({V})\)?\s*)?({SUP}\s*)?(?:\(?({V})\)?\s*)?{SC_R}\s*{MG}{PG}"
        ),
        _scr,
    ),
    (re.compile(rf"(?:{OB})({Y})({V})\s*{SC_R}\s*{P}"), _scr_glued),
    (
        re.compile(
            rf"{LEAD}(?:{OB})?({Y})(?:{CB})?\s*{MG}(?:\(?({V})\)?\s*)?({SUP}\s*)?(?:\(?({V})\)?\s*)?{SC_C}\s*{MG}{PG}"
        ),
        _scc,
    ),
    # Not in the gate: `sec` for `SCC` only between a bracketed year with a volume and a page.
    (re.compile(rf"{LEAD}{OB}({Y}){CB}\s*({V})\s*sec\s*{P}"), _sec),
    (
        re.compile(rf"\bA\.?\s?I\.?\s?R\.?\s*(?:{OB})?({Y})(?:{CB})?\s*([A-Z][A-Za-z\.\s]{{0,12}}?)\s*{P}"),
        _air,
    ),
    (re.compile(rf"(?:{OB})?({Y})(?:{CB})?\s*\(?({V})\)?\s*S[Cc][Aa][Ll][Ee]\s*{P}"), _scale),
    (re.compile(rf"\bJ\.?\s?T\.?\s*(?:{OB})?({Y})(?:{CB})?\s*\(?({V})\)?\s*S\.?\s?C\.?\s*{P}"), _jt),
    # Not in the gate: `2002( 2 ) JT 329`.
    (re.compile(rf"\b({Y})\s*\(\s*({V})\s*\)\s*J\.?\s?T\.?\s*{P}"), _jt),
    (
        re.compile(
            rf"\b[I1]\.?\s?L\.?\s?R\.?\s*(?:{OB})?({Y})(?:{CB})?\s*(?:\(?({V})\)?\s*)?([A-Z][A-Za-z\.&\s]{{0,12}}?)\s*{P}"
        ),
        _ilr,
    ),
    (re.compile(rf"\bI\.?\s?L\.?\s?R\.?\s*({V})\s*([A-Z][a-z\.]{{2,8}})\.?\s*{P}"), _ilr_no_year),
    (
        re.compile(rf"{OB}({Y}){CB}\s*(?:({V})\s+)?((?:[A-Z][A-Za-z]{{0,5}}\.?\s?(?:&\s?)?){{1,5}}?)\s*{P}"),
        _general,
    ),
    (
        re.compile(
            r"\b(\d{1,3})\s+((?:C\.?\s?L\.?\s?R\.?|U\.?\s?S\.?|I\.?\s?A\.?|L\.?\s?Ed\.?|I\.?\s?T\.?\s?R\.?"
            r"|S\.?\s?T\.?\s?C\.?|T\.?\s?C\.?|Mad\.?|Bom\.?|Cal\.?|All\.?|Pat\.?|Lah\.?))\s+" + P
        ),
        _volume_first,
    ),
]

_SUPREME_COURT = {"SCR", "SCC", "INSC", "JT", "SCALE"}
_HIGH_COURT = {"ILR"} | {
    _other(r) for r in ("KLT", "MLJ", "BomLR", "KantLJ", "CTC", "Mad", "Bom", "Cal", "All", "Pat", "Lah")
}
_FOREIGN = {_other(r) for r in ("AC", "QB", "KB", "WLR", "AllER", "Ch", "US", "CLR", "LEd", "SCt")}
_NOT_HIGH_COURT = {"PC", "FC"}  # AIR and SCC OnLine court codes of the Privy Council and Federal Court


def _category(parts: _Parts) -> str:
    if parts.reporter in _SUPREME_COURT:
        return "supreme_court"
    if parts.reporter in ("AIR", "SCCOL"):
        court = parts.canon.split()[-2]
        return "supreme_court" if court == "SC" else "unknown" if court in _NOT_HIGH_COURT else "high_court"
    if parts.reporter in _HIGH_COURT:
        return "high_court"
    return "foreign" if parts.reporter in _FOREIGN else "unknown"


def _is_own(parts: _Parts, path: str | None, case_id: str | None) -> bool:
    """The Judgment's own INSC (its `case_id`), or an SCR string inside its own pages, as in the gate."""
    if parts.reporter == "INSC":
        return bool(case_id) and parts.canon.replace(" ", "") == case_id.replace(" ", "").upper()
    own = _own_citation(path)
    return (
        parts.reporter == "SCR"
        and own is not None
        and parts.year == int(own.year)
        and parts.volume in (int(own.volume), None)
        and int(own.first_page) <= parts.page <= int(own.last_page)
    )


# Paragraph numbers: `1159`, `11-14 and 16`, `60 to 70`. A number followed by a bracket or a
# volume starts the next citation (`para 33, (2001) 3 SCC 179`), so it is not read.
_NUMS = r"\d{1,4}(?:\s*(?:[-–]|to|and|&|,)\s*\d{1,4}(?!\s*[(\[]?\d))*"
# What a Judgment writes right after a string: an optional page (`at p. 188`), then the cited
# paragraph (`para 15`) and the author (`per Sikri CJ`), each kept as written.
_PINPOINT = re.compile(
    rf"[\s,:(\[]*(?:at\s*)?(?:(?:pp?\.|pages?)\s*{_NUMS}[\s,:(\[]*)?(?:(?:at|in)\s*)?"
    rf"(?:((?i:paras?|paragraphs?)\.?\s*(?:{_NUMS}|\(\s*{_NUMS}\s*\)))[\s,(\[]*)?"
    r"(per\s+[A-Z][A-Za-z.\s]{0,40}?[,\s]+(?:CJI|C\.\s?J\.?|CJ|JJ\.?|J\.?)(?![A-Za-z]))?"
)


# Case names: a run of capitalised words (with joining words) on each side of `v.` or `versus`.
# Words do not cross a line break, but the separator may (`JOSEPH SHINE v.\nUNION OF INDIA`).
_WORD = r"(?:[A-Z][A-Za-z.&'/-]*|\([A-Z]\))"
_JOIN = r"(?:of|and|&|the|for|by|through|alias)"
_PARTY = rf"(?:{_WORD}[ \t]+(?:(?:{_WORD}|{_JOIN})[ \t]+){{0,8}})?{_WORD}"
_NAME = re.compile(rf"\b{_PARTY}\s+(?:[vV][sS]?\.|[vV][sS]\b|[vV]ersus|VERSUS)\s+{_PARTY}")
_LEAD_IN = re.compile(r"^(?:(?:In|See|Cf\.|Also|Case Law Cited)\s+)+")

# Ported from the data gate (`legal_rules.py`): party normalisation and the name before a string.
_ABBR = [(r"\bu\s?\.?\s?o\s?\.?\s?i\b\.?", "union of india"), (r"\bu\.\s?p\.", "uttar pradesh"),
         (r"\bup\b", "uttar pradesh"), (r"\bm\.\s?p\.", "madhya pradesh"), (r"\bmp\b", "madhya pradesh"),
         (r"\ba\.\s?p\.", "andhra pradesh"), (r"\bap\b", "andhra pradesh"),
         (r"\bh\.\s?p\.", "himachal pradesh"), (r"\bt\.\s?n\.", "tamil nadu"),
         (r"\bw\.\s?b\.", "west bengal"), (r"\bj\s?&\s?k\b", "jammu kashmir"),
         (r"\bmaharastra\b", "maharashtra"),
         (r"\bcit\b", "commissioner income tax"), (r"\bc\.i\.t\.", "commissioner income tax"),
         (r"\bcto\b", "commercial tax officer")]  # fmt: skip
# The gate's list plus `corp`: metadata writes "ANTRIX CORP. LTD." for "Antrix Corporation Limited".
_STOP = set(
    re.findall(
        r"\w+",
        """the of and or an a in at by for ors others anr another etc ltd limited pvt private co company corp
        corporation corpn m s ms mr shri sri smt dr appellant respondent petitioner lrs thr through vs v""",
    )
)
_SEPARATOR = re.compile(r"\s+(?:[vV][sS]?\.?|[vV]ersus|VERSUS)\s+")
_NAME_BEFORE = re.compile(
    r"([A-Z][^;:\[\]\(\)]{1,110}?)\s+(?:v\.|vs\.?|V\.|Vs\.?|versus|v)\s+([A-Z][^;:\[\]\(\)]{1,110}?)[\s,;]*[-–]?\s*$"
)
_LABEL = re.compile(
    r"^[\-–—\s]*(?:overruled|held not good law|held not correct law|held inapplicable|referred to|relied on"
    r"|relied upon|followed|distinguished|approved|affirmed|explained|considered|applied|dissented from)"
    r"[\s\.,;:]*",
    re.I,
)
# The gate's boundaries plus a spaced dash, which ends a headnote item (`182 - relied on. Tata ...`).
_BOUNDARY = re.compile(
    r"(?:;\s|\]\s|\s[-–—]\s|(?<=[a-z]{3})\.\s(?=[A-Z])|\.\s(?=[A-Z][a-z]+\s[a-z])"
    r"|\bin\s(?=[A-Z])|\bIn\s(?=[A-Z])|\bof\s(?=[A-Z][a-z]+\s+(?:v\.|vs))|\bsee\s|\bSee\s|\bunder\s"
    r"|\bfollowed\s|\band\s(?=[A-Z][^ ]* .{0,50} v\.))"
)


def norm_party(s: str) -> list[str]:
    """A party name as words, with abbreviations spelled out and common filler words removed."""
    s = unicodedata.normalize("NFKC", s or "").lower()
    for a, b in _ABBR:
        s = re.sub(a, b, s)
    s = re.sub(r"\b(and|&)\s+(ors?|others?|anr|another|etc)\b\.?", " ", s)
    return [w for w in re.findall(r"[a-z]+", s) if w not in _STOP and len(w) > 1]


def name_key(name: str) -> str | None:
    """`petitioner words v respondent words`, each side sorted; None unless both sides have words.
    Equal keys mean both parties match: `name` resolution compares these keys."""
    sides = _SEPARATOR.split(name, maxsplit=1)
    if len(sides) != 2:
        return None
    words = [sorted(set(norm_party(side))) for side in sides]
    return " v ".join(" ".join(w) for w in words) if all(words) else None


def name_before(text: str, start: int, floor: int = 0) -> str | None:
    """The case name written just before a citation string, never before `floor` (the end of the
    previous string). Ported from the gate, but returns the name as written."""
    lo = max(floor, start - 260)
    w = text[lo:start]
    for rx in (
        re.compile(r"^[\s,;:.\]\)]+(?:\([^)]{0,20}\))?[\s,;:.]*"),
        _LABEL,
        re.compile(r"^(?:\[?[A-Z0-9\-, ;]{0,14}\]?)\s*\.[\-\.\s]*(?=[A-Z])"),
    ):
        if m := rx.match(w):
            lo, w = lo + m.end(), w[m.end() :]
    w = re.sub(r"[\[\(]\s*$", "", w)
    # The gate tried only the text after the last boundary, but `. Union of` after `v` is one too.
    cuts = [m.end() for m in _BOUNDARY.finditer(w)][::-1] + [0]
    base, m = next(((lo + c, m) for c in cuts if (m := _NAME_BEFORE.search(w[c:]))), (lo, None))
    if not m or re.search(r",\s+[a-z]", m.group(2)):  # a clause follows the name: it is not "before"
        return None
    name = text[base + m.start(1) : base + m.end(2)].strip(" ,.")
    return re.sub(r"\s+reported\s+(?:as|in)$", "", _LEAD_IN.sub("", name)) or None


def _names(text: str, title: str | None, strings: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Spans of "X v. Y" case names, except names inside a citation string and the Judgment's own
    title. The own title is a name that shares a word with the metadata title and is on the first
    line (the cause title) or has its respondent in capitals (running titles)."""
    own = set(norm_party(title or "")) - {"versus", "state", "union", "india"}
    spans = []
    for m in _NAME.finditer(text):
        s = m.start() + _LEAD_IN.match(m.group()).end() if _LEAD_IN.match(m.group()) else m.start()
        raw = text[s : m.end()]
        if name_key(raw) is None or any(s < b and a < m.end() for a, b in strings):
            continue
        first_line = "\n" not in text[:s]
        if (first_line or _SEPARATOR.split(raw, 1)[1].isupper()) and own & set(norm_party(raw)):
            continue
        spans.append((s, m.end()))
    return spans


# Between a found case name and the citation string it names: `Joseph Shine v. Union of India reported as`.
_GAP = re.compile(r"[\s,;:\-–]*(?:reported\s+(?:as|in)\s*)?")


def _name_for(text: str, start: int, floor: int, names: list[tuple[int, int]]) -> str | None:
    """The case name written before a string: a found name just before it, else `name_before`. The
    found name is whole where the gate's boundaries cut `State of Punjab v. X` to `Punjab v. X`."""
    for a, b in names:
        if floor <= a and b <= start and _GAP.fullmatch(text, b, start):
            return text[a:b]
    return name_before(text, start, floor)


# Two strings form one Parallel citation when only `:` or `=` (after an optional `;`) lies between them.
_PARALLEL = re.compile(r"\s*;?\s*[:=]\s*")


def _containing(spans: list, offset: int):
    return next((s for s in spans if s.start <= offset < s.end), None)


def _floor(previous_end: int, paragraphs: list[Paragraph], start: int) -> int:
    """Where the name before a string may start: after the previous string, in the same paragraph."""
    para = _containing(paragraphs, start)
    return max(previous_end, para.start if para else 0)


def parse_judgment(
    text: str,
    opinions: list[Opinion],
    paragraphs: list[Paragraph],
    *,
    path: str | None = None,
    case_id: str | None = None,
    title: str | None = None,
) -> Parsed:
    """`path`, `case_id` and `title` name the Judgment itself, so that its own citation and its own
    case name are dropped."""
    found: list[tuple[int, int, _Parts]] = []
    for rx, read in _FORMS:
        for m in rx.finditer(text):
            s, e = m.span()
            if any(s < b and a < e for a, b, _ in found):
                continue
            if (parts := read(m.groups())) and not _is_own(parts, path, case_id):
                found.append((s, e, parts))
    found.sort(key=lambda f: f[0])

    def place(s: int, e: int) -> dict:
        para, opinion = _containing(paragraphs, s), _containing(opinions, s)
        return dict(raw=text[s:e], start=s, end=e, opinion=opinion.number if opinion else 1,
                    paragraph=para.number if para else None)  # fmt: skip

    names = _names(text, title, [(s, e) for s, e, _ in found])
    citations = []
    group, name = 0, None
    for i, (s, e, parts) in enumerate(found):
        if not i or not _PARALLEL.fullmatch(text, found[i - 1][1], s):
            # A new group: its name is the one before its first string (as in the data gate).
            group += 1
            name = _name_for(text, s, _floor(found[i - 1][1] if i else 0, paragraphs, s), names)
        pin = _PINPOINT.match(text, e)
        citations.append(
            Citation(
                **place(s, e),
                category=_category(parts),
                reporter=parts.reporter,
                canon=parts.canon,
                year=parts.year,
                supp=parts.supp,
                volume=parts.volume,
                page=parts.page,
                group=group,
                case_name=name,
                cited_paragraph=pin[1],
                cited_author=pin[2],
            )
        )
    citations += [
        Citation(
            **place(s, e),
            category="unknown",
            reporter=None,
            canon=None,
            year=None,
            supp=False,
            volume=None,
            page=None,
            case_name=text[s:e],
        )  # fmt: skip
        for s, e in names
    ]
    # These modules import this one.
    from indian_sc_judgments_mcp.citations.short_names import link_mentions
    from indian_sc_judgments_mcp.treatment.headnotes import headnote_labels
    from indian_sc_judgments_mcp.treatment.patterns import treatment_sentences

    citations = link_mentions(text, sorted(citations, key=lambda c: c.start), place)
    return Parsed(
        citations, treatment_sentences(text, citations, paragraphs), headnote_labels(text, citations)
    )
