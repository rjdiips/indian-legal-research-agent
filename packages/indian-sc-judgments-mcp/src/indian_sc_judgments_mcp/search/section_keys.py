"""Statute-section keys: turn mentions such as `Section 438 CrPC` into `crpc-1973:438` (ticket 08).

Pure. The Act list is committed as `acts.json`, derived from the titles of the Annotated Central Acts
dataset (Zenodo record 5088102). A mention without an Act name takes the Act named last before it in
the same text, as the spec says. An Article always belongs to the Constitution, which needs no name.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

_ACTS_FILE = Path(__file__).with_name("acts.json")


@dataclass(frozen=True)
class Act:
    title: str
    short_forms: tuple[str, ...]
    key: str


@dataclass(frozen=True)
class ActList:
    dataset_record_id: str
    acts: tuple[Act, ...]


def _load() -> ActList:
    data = json.loads(_ACTS_FILE.read_text(encoding="utf-8"))
    return ActList(
        dataset_record_id=data["dataset"]["record_id"],
        acts=tuple(
            Act(a["title"], tuple(a["short_forms"]), a["key"]) for a in data["acts"]
        ),
    )


ACTS = _load()

# `Section 438`, `s. 438`, `Sec. 438`, `sec 438`; and `Article 21`, `Art. 21`.
_SECTION = re.compile(r"\b(?:section|sec|s)\.?\s*(?:no\.?\s*)?(\d{1,4}[A-Za-z]?)\b", re.I)
_ARTICLE = re.compile(r"\b(?:article|art)\.?\s*(\d{1,3}[A-Za-z]?)\b", re.I)
# Text allowed between a section number and the Act it belongs to: `of the Code of ...`.
_OF = re.compile(r"[\s,.;:()\[\]-]*(?:of\s+)?(?:the\s+)?", re.I)
_MAX_GAP = 90  # characters between `438` and `Code of Criminal Procedure`


def _act_mentions(text: str, acts: tuple[Act, ...]) -> list[tuple[int, int, str]]:
    mentions: list[tuple[int, int, str]] = []
    for act in acts:
        for form in (act.title, *act.short_forms):
            if not form:
                continue
            pattern = re.compile(
                r"(?<![A-Za-z0-9])" + re.escape(form) + r"(?![A-Za-z0-9])", re.I
            )
            for match in pattern.finditer(text):
                mentions.append((match.start(), match.end(), act.key))
    mentions.sort()
    return mentions


def section_keys(text: str, acts: ActList = ACTS) -> list[str]:
    mentions = _act_mentions(text, acts.acts)
    keys: list[str] = []
    for match in _SECTION.finditer(text):
        number = match[1]
        key = _owner(text, match.start(), match.end(), mentions)
        if key:
            keys.append(f"{key}:{number}")
    for match in _ARTICLE.finditer(text):
        keys.append(f"constitution:{match[1]}")
    return sorted(dict.fromkeys(keys))


def _owner(text: str, start: int, end: int, mentions: list[tuple[int, int, str]]) -> str | None:
    """The Act written just after the number (`438 CrPC`), else the one named last before it."""
    following = next((m for m in mentions if m[0] >= end), None)
    if following and following[0] - end <= _MAX_GAP and _OF.fullmatch(text[end : following[0]]):
        return following[2]
    preceding = [m for m in mentions if m[1] <= start]
    return preceding[-1][2] if preceding else None
