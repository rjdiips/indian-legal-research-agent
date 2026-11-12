"""Supra mentions and Short names (Day 3).

`link_mentions` is pure. It finds each Supra mention ("Antrix (supra)") and each bare Short name
("Joseph Shine") and links it to the earlier Citation of that case in the same Judgment, in any
Opinion. A case is the set of earlier Citations whose case names have one `name_key`; its Short names
are its parties as written, except Generic parties. A mention links to the case's first citation
string, else to its first case name. It is never searched for across the corpus.
`resolve_by_link` copies the linked Citation's Resolution to the mention, after all other methods.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import replace

import psycopg

from indian_sc_judgments_mcp.citations.extract import (
    _LEAD_IN,
    _PARTY,
    _SEPARATOR,
    Citation,
    name_key,
    norm_party,
)

# Generic parties, as `norm_party` words: a party that starts with one of these is shared by too
# many cases to name one. Extend only through a test.
_GENERIC = re.compile(
    r"^(?:state|union india|union territory|government|govt|commissioner|collector|secretary"
    r"|income tax officer|assistant commissioner|deputy commissioner|central bureau investigation|cbi"
    r"|enforcement directorate|directorate enforcement|reserve bank india|official liquidator"
    r"|public prosecutor|king|emperor|crown|rex|queen)\b"
)


def is_generic(party: str) -> bool:
    return bool(_GENERIC.match(" ".join(norm_party(party))))


# `Antrix (supra)`, `Sadhu Singh’s case (supra)`, `Justice KS Puttaswamy (9J) (supra)`.
_SUPRA = re.compile(
    rf"({_PARTY})(?:['’]s)?(?:\s+case)?\s*(?:\(\w{{1,4}}\)\s*)?[(\[]\s*(?:[Ss]upra|SUPRA)\b\s*[)\]]?"
)
# What a party's Short name leaves out: `M/s` before it, `and Others` after it.
_PARTY_EDGES = re.compile(
    r"^M/[Ss]\.?\s*|(?:[\s,]+(?:(?:and|&)\s+)?(?:Ors?|Others?|Anr|Another|Etc|etc)\b.*)?[\s,.;]*$"
)

_VS_AFTER = re.compile(r"(?:[\s,]+(?:and|&)\s+\w+|[\s,]+etc)?\.?\s+(?:[vV][sS]?\.?|[vV]ersus|VERSUS)\s")
_VS_BEFORE = re.compile(r"(?:\b[vV][sS]?\.?|[vV]ersus|VERSUS)\s+$")


def _short_names(case_name: str) -> list[str]:
    sides = (_PARTY_EDGES.sub("", s) for s in _SEPARATOR.split(case_name, maxsplit=1))
    return [s for s in sides if norm_party(s) and not is_generic(s)]


def link_mentions(text: str, citations: list[Citation], place: Callable[[int, int], dict]) -> list[Citation]:
    """`citations` in text order, with the Supra mentions and Short names added, in text order.
    `place` gives a span's raw text, offsets, Opinion and paragraph."""
    taken = [(c.start, c.end) for c in citations]
    keyed = [(i, c, key) for i, c in enumerate(citations) if c.case_name and (key := name_key(c.case_name))]
    names = {key: _short_names(c.case_name) for _, c, key in reversed(keyed)}  # from the first Citation
    first = {key: i for i, _, key in reversed(keyed)}
    first_string = {key: i for i, c, key in reversed(keyed) if c.reporter}

    def target(key: str, before: int) -> int | None:
        """The Citation of a case to link to, from those ending before an offset: its first string,
        else its first case name."""
        for i in (first_string.get(key), first[key]):
            if i is not None and citations[i].end <= before:
                return i
        return None

    def cases(before: int) -> dict[str, tuple[int, list[str]]]:
        """Cases cited before an offset: `name_key` -> (index of the Citation to link to, Short names)."""
        return {k: (t, names[k]) for k in first if (t := target(k, before)) is not None}

    def free(s: int, e: int) -> bool:
        return not any(s < b and a < e for a, b in taken)

    mentions: dict[tuple[int, int], dict[str, int]] = {}  # span -> case key -> Citation to link to
    for m in _SUPRA.finditer(text):
        s = m.start() + (lead.end() if (lead := _LEAD_IN.match(m[1])) else 0)
        name = text[s : m.end(1)]
        if not free(s, m.end()):
            continue
        words = set(norm_party(name))
        earlier = {} if not words or is_generic(name) else cases(s)
        mentions[s, m.end()] = {
            k: t for k, (t, sides) in earlier.items() if any(words <= set(norm_party(x)) for x in sides)
        }
    taken += mentions

    short: dict[tuple[int, int], dict[str, int]] = {}
    for key, (_, sides) in cases(len(text)).items():
        for side in sides:
            # Starts with the literal name, so `re` scans fast; the character before is checked below.
            for m in re.finditer(r"\s+".join(map(re.escape, side.split())) + r"(?!\w)", text):
                if m.start() and (text[m.start() - 1].isalnum() or text[m.start() - 1] in "_-"):
                    continue
                # A party of a case name written again is no Short name: `v.` or `versus` stands next to it.
                if _VS_AFTER.match(text, m.end()) or _VS_BEFORE.search(
                    text, max(0, m.start() - 12), m.start()
                ):
                    continue
                if (t := target(key, m.start())) is not None:
                    short.setdefault(m.span(), {})[key] = t
    for span in sorted(short, key=lambda sp: (sp[0], -sp[1])):  # the longest of overlapping names wins
        if free(*span):
            mentions[span] = short[span]
            taken.append(span)

    added = [
        Citation(**place(s, e), category="unknown", reporter=None, canon=None, year=None, supp=False,
                 volume=None, page=None, matches=len(hits),
                 refers_to=next(iter(hits.values())) if len(hits) == 1 else None)
        for (s, e), hits in mentions.items()
    ]  # fmt: skip
    out = sorted(citations + added, key=lambda c: c.start)
    index = {id(c): i for i, c in enumerate(out)}
    return [
        c if c.refers_to is None else replace(c, refers_to=index[id(citations[c.refers_to])]) for c in out
    ]


# The method comes from the mention's own text: a Supra mention says "supra", a Short name does not.
_RESOLVE_BY_LINK = """
UPDATE citations c
SET cited_path = e.cited_path,
    candidates = e.candidates,
    method = CASE WHEN e.cited_path IS NOT NULL THEN
                 CASE WHEN c.raw ILIKE '%supra%' THEN 'supra' ELSE 'short_name' END END
FROM citations e
WHERE c.refers_to = e.id
"""


def resolve_by_link(conn: psycopg.Connection) -> None:
    """`supra` and `short_name`: each mention takes the Resolution of the earlier Citation it links
    to. Run it after all other methods. A mention linked to an Unresolved Citation stays Unresolved."""
    conn.execute(_RESOLVE_BY_LINK)
