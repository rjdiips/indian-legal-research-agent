"""Supra mentions and Short names (Day 3).

`link_mentions` is pure. It finds each Supra mention ("Antrix (supra)") and each bare Short name
("Joseph Shine") and links it to the earlier Citation of that case in the same Judgment, in any
Opinion. A case is the set of earlier Citations whose case names have one `name_key`; its Short names
are its parties as written, except Generic parties, and their distinctive leading words ("Kesavananda").
A mention links to the case's first citation string, else to its first case name. It is never searched
for across the corpus.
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


# Capitalised words too common to name a case alone: legal words, titles and places. Extend through a test.
_COMMON = set(
    re.findall(
        r"\w+",
        """state court section article union india indian government supreme high bench justice judge learned
    honble counsel senior advocate appellant respondent petitioner accused company corporation limited bank
    board authority council commission committee municipal national central public general district city
    development trust society association industries mills works hospital university college school
    the this that these those there then when where which while under upon after before also further however
    hence thus shri kumari master messrs delhi bombay mumbai calcutta kolkata madras chennai kerala
    punjab haryana bihar bengal gujarat rajasthan karnataka mysore assam orissa odisha goa jammu kashmir
    maharashtra telangana andhra tamil uttar madhya himachal uttarakhand jharkhand chhattisgarh tripura
    manipur meghalaya nagaland mizoram sikkim arunachal pondicherry puducherry chandigarh new east west north
    south inspector superintendent director officer registrar manager chairman president secretary
    magistrate commissioner collector chief deputy assistant special regional department ministry united
    royal kingdom england london birmingham marine insurance railway railways electricity transport
    finance trading services industrial international""",
    )
)


def _distinctive(word: str, words: set[str]) -> bool:
    """A word that can stand for its party: capitalised, four letters or more, not a common word, and
    never written in lower case in the Judgment (so no English word that starts a sentence). `words`
    holds the Judgment's words as written."""
    return (
        bool(re.fullmatch(r"[A-Z][a-z]{3,}", word))
        and word.lower() not in _COMMON
        and word.lower() not in words
    )


def _short_names(case_name: str, words: set[str]) -> list[str]:
    """The parties as written, except Generic parties, and the leading words of each party that start
    and end with a distinctive word: `Kesavananda` and `Kesavananda Bharati` for
    `Kesavananda Bharati Sripadagalvaru`."""
    sides = (_PARTY_EDGES.sub("", s) for s in _SEPARATOR.split(case_name, maxsplit=1))
    out = []
    for side in sides:
        if not norm_party(side) or is_generic(side):
            continue
        out.append(side)
        parts = side.split()
        if _distinctive(parts[0], words):
            out += [" ".join(parts[:k]) for k in range(1, len(parts)) if _distinctive(parts[k - 1], words)]
    return out


def link_mentions(text: str, citations: list[Citation], place: Callable[[int, int], dict]) -> list[Citation]:
    """`citations` in text order, with the Supra mentions and Short names added, in text order.
    `place` gives a span's raw text, offsets, Opinion and paragraph."""
    taken = [(c.start, c.end) for c in citations]
    keyed = [(i, c, key) for i, c in enumerate(citations) if c.case_name and (key := name_key(c.case_name))]
    written = set(re.findall(r"\w+", text))  # once per Judgment, for `_distinctive`
    names = {
        key: _short_names(c.case_name, written) for _, c, key in reversed(keyed)
    }  # from the first Citation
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
    written_again: list[tuple[int, int]] = []
    for key, (_, sides) in cases(len(text)).items():
        for side in sides:
            # Leading words followed by the next word of their party name the party's longer form,
            # which is matched on its own if it is a Short name (`Emerald` in `Emerald Court`).
            rest = next((x[len(side) :].split()[0] for x in sides if x.startswith(side + " ")), None)
            after = rf"(?!\s+{re.escape(rest)}(?!\w))" if rest else ""
            # Starts with the literal name, so `re` scans fast; the character before is checked below.
            for m in re.finditer(r"\s+".join(map(re.escape, side.split())) + r"(?!\w)" + after, text):
                if m.start() and (text[m.start() - 1].isalnum() or text[m.start() - 1] in "_-"):
                    continue
                # A party of a case name written again is no Short name: `v.` or `versus` stands next to it.
                if _VS_AFTER.match(text, m.end()) or _VS_BEFORE.search(
                    text, max(0, m.start() - 12), m.start()
                ):
                    written_again.append(m.span())  # its leading words are no Short name either
                    continue
                if (t := target(key, m.start())) is not None:
                    short.setdefault(m.span(), {})[key] = t
    taken += written_again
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
