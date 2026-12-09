"""Chunking: turn a Judgment's cleaned text and paragraph offsets into searchable chunks (ticket 07).

Pure: the cleaned text and the paragraph spans go in; chunks come out. One chunk covers each
numbered Pinpoint paragraph. A paragraph over `MAX_WORDS` splits at sentence boundaries, and every
part keeps the paragraph's number. The text before the first numbered paragraph is split the same way
into `headnote` chunks, because it is the editor's headnote or the Judgment's opening. A Judgment
with no numbered paragraphs has `body` chunks for the whole text, with paragraph NULL: dense search
and the reranker read only 512 tokens, so a whole text of thousands of words must be windowed too.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Literal, Protocol

CHUNKER_VERSION = "2"
MAX_WORDS = 400

# A sentence ends after `.`, `!` or `?`, a closing mark, and whitespace, before a capital letter,
# digit or opening quote. Abbreviations such as `J.` or `s.` do not end a sentence.
_SENTENCE_END = re.compile(r"[.!?][\"')\]]?\s+(?=[\"'(\[]?[A-Z0-9])")
_WORD = re.compile(r"\S+")
_ABBREVIATIONS = frozenset(
    {
        "j", "jj", "cj", "cji", "v", "vs", "no", "nos", "s", "sec", "art", "article", "para",
        "paras", "pp", "p", "mr", "mrs", "ms", "dr", "hon", "ltd", "co", "corp", "inc", "govt",
        "anr", "ors", "etc", "viz", "i.e", "e.g", "u/s", "r/w",
    }
)  # fmt: skip


class Span(Protocol):
    """The paragraph fields the chunker reads. `paragraphs` rows and the package's `Paragraph` fit."""

    ordinal: int
    number: int | None
    opinion: int
    start: int
    end: int


@dataclass(frozen=True)
class ParagraphSpan:
    ordinal: int
    number: int | None
    opinion: int
    start: int
    end: int


@dataclass(frozen=True)
class Chunk:
    ordinal: int  # 1, 2, ... in document order
    opinion: int
    paragraph: int | None
    section: Literal["headnote", "body"]
    start: int  # offsets into the cleaned text
    end: int
    text: str

    def chunk_id(self, path: str) -> str:
        """Stable for the same place and text, so a rerun keeps the chunk's vector."""
        key = f"{path}|{self.opinion}|{self.paragraph}|{self.section}|{self.text}"
        return hashlib.sha256(key.encode()).hexdigest()[:32]


def chunk_judgment(text: str, paragraphs: list[Span]) -> list[Chunk]:
    numbered = sorted((p for p in paragraphs if p.number is not None), key=lambda p: p.start)
    found: list[Chunk] = []
    if numbered:
        for start, end in _windows(text, 0, numbered[0].start):
            if end <= start:  # a split at whitespace must not make an empty chunk
                continue
            found.append(
                Chunk(
                    len(found) + 1,
                    numbered[0].opinion,
                    None,
                    "headnote",
                    start,
                    end,
                    text[start:end],
                )
            )
        for paragraph in numbered:
            for start, end in _windows(text, paragraph.start, paragraph.end):
                if end <= start:
                    continue
                found.append(
                    Chunk(
                        len(found) + 1,
                        paragraph.opinion,
                        paragraph.number,
                        "body",
                        start,
                        end,
                        text[start:end],
                    )
                )
        return found

    opinion = paragraphs[0].opinion if paragraphs else 1
    for start, end in _windows(text, 0, len(text)):
        if end <= start:
            continue
        found.append(Chunk(len(found) + 1, opinion, None, "body", start, end, text[start:end]))
    return found


def _trimmed(text: str, start: int, end: int) -> tuple[int, int, str] | None:
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    return (start, end, text[start:end]) if start < end else None


def _sentences(text: str, start: int, end: int) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    pos = start
    for match in _SENTENCE_END.finditer(text, start, end):
        before = text[start : match.start()].rsplit(None, 1)
        word = before[-1].rstrip(".!?").lower() if before else ""
        if word in _ABBREVIATIONS:
            continue
        spans.append((pos, match.end()))
        pos = match.end()
    if pos < end:
        spans.append((pos, end))
    return spans


def _words(text: str, start: int, end: int) -> list[tuple[int, int]]:
    """Word spans as absolute offsets into `text`."""
    return [(m.start(), m.end()) for m in _WORD.finditer(text, start, end)]


def _windows(text: str, start: int, end: int) -> list[tuple[int, int]]:
    """Greedy windows of at most `MAX_WORDS` words, cut at sentence boundaries where possible."""
    windows: list[tuple[int, int]] = []
    current: tuple[int, int] | None = None
    count = 0
    for s, e in _sentences(text, start, end):
        words = len(text[s:e].split())
        if words > MAX_WORDS:  # a single sentence too long for one chunk: cut it by words
            if current:
                windows.append(_span(text, *current))
                current, count = None, 0
            pieces = _words(text, s, e)
            for i in range(0, len(pieces), MAX_WORDS):
                group = pieces[i : i + MAX_WORDS]
                windows.append((group[0][0], group[-1][1]))
            continue
        if current is not None and count + words > MAX_WORDS:
            windows.append(_span(text, *current))
            current, count = None, 0
        current = (s, e) if current is None else (current[0], e)
        count += words
    if current:
        windows.append(_span(text, *current))
    return windows


def _span(text: str, start: int, end: int) -> tuple[int, int]:
    trimmed = _trimmed(text, start, end)
    return trimmed[:2] if trimmed else (start, start)
