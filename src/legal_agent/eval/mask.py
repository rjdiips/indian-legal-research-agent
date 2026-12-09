"""`legal-agent mask`: build the Masked cases of a Snapshot in Postgres (spec stories 5-11, 19-21).

One case per numbered Pinpoint paragraph that cites an earlier Judgment with text. A Judgment with no
numbered paragraphs gives one case per body chunk window that starts after the judgment-start line
and cites one (verification 1, fix 2; verification 1b excludes the headnote, "referred to" lists and
counsel), so the decades before the 1990s have cases. The Gold set is every distinct Resolved Cited
Judgment of the paragraph or window that has text and a Decision date strictly before the Citing
Judgment's. Masking itself is `eval.masking.mask`. `chunk` must run first: it supplies the windows and
the term frequencies that pick the distinctive party words (fix 3).
"""

from __future__ import annotations

import datetime as dt
import hashlib
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import NamedTuple

import psycopg

from indian_sc_judgments_mcp.corpus.structure import clean_text_path
from indian_sc_judgments_mcp.search import terms
from indian_sc_judgments_mcp.search.chunk import CHUNKER_VERSION
from legal_agent.db.corpus import snapshot_manifest
from legal_agent.eval.masking import (
    MASKER_VERSION,
    Dropped,
    Gold,
    distinctive_words,
    judgment_start,
    mask,
    near_marker_words,
)


@dataclass
class MaskReport:
    snapshot_id: str
    cases: int = 0
    gold_judgments: int = 0
    # Gold Judgments of the cases that masking dropped. They are not in `gold_judgments`.
    gold_dropped: int = 0
    # Cases lost to masking: leak_name, leak_citation, too_short.
    dropped: dict[str, int] = field(default_factory=lambda: dict.fromkeys(_DROPS, 0))
    # Of `leak_name`, the cases each part dropped (verification 1b gives the parts names).
    dropped_by_whole_name: int = 0
    dropped_by_word: int = 0
    dropped_by_near_marker: int = 0
    # Cases kept, by source.
    cases_by_source: dict[str, int] = field(default_factory=lambda: dict.fromkeys(_SOURCES, 0))
    # Cases left out because the Citing Judgment or a Gold Judgment has no Decision date.
    no_date_cases: int = 0
    # Judgments with no numbered paragraphs, by whether `judgment_start` found the judgment proper.
    unnumbered_with_start: int = 0
    unnumbered_without_start: int = 0
    # Resolved Citations in an unnumbered Judgment that fall before its judgment-start line.
    before_start_line: int = 0
    # Cited Judgments (one per paragraph or window and Judgment) kept out of a Gold set.
    excluded: dict[str, int] = field(default_factory=lambda: {"cited_not_earlier": 0})


_DROPS = ("leak_name", "leak_citation", "too_short")
_SOURCES = ("paragraph", "window")


class CitationRow(NamedTuple):
    """One Citation span of an Opinion, with the Resolved Judgment's metadata when there is one."""

    cited_path: str | None
    decided: dt.date | None  # its Decision date
    has_text: bool
    petitioner: str | None
    respondent: str | None
    citation: str | None
    start: int  # offsets into the cleaned text
    end: int

    def gold_row(self) -> tuple:
        return (self.cited_path, self.decided, self.has_text, self.petitioner,
                self.respondent, self.citation)  # fmt: skip


def case_id(citing_path: str, opinion: int, paragraph: int) -> str:
    return hashlib.sha256(f"{citing_path}|{opinion}|{paragraph}".encode()).hexdigest()[:32]


def window_case_id(citing_path: str, opinion: int, window_start: int) -> str:
    """The same shape as `case_id`, with the window's start offset in place of the paragraph number."""
    return hashlib.sha256(f"{citing_path}|{opinion}|{window_start}".encode()).hexdigest()[:32]


def mask_cases(conn: psycopg.Connection, *, data_home: Path, snapshot_id: str | None = None) -> MaskReport:
    snapshot_id = snapshot_id or snapshot_manifest(conn)["snapshot_id"]
    report = MaskReport(snapshot_id)
    frequencies = _frequencies(conn)
    rows: list[tuple] = []
    counted_unnumbered: set[str] = set()

    for citing_path, as_of, quality, links in _links_by_judgment(conn):
        text = clean_text_path(data_home, citing_path).read_text(encoding="utf-8")
        for (opinion, number), cited in links.items():
            gold = _gold(cited, as_of, report)
            if not gold:
                continue
            paragraph_text, spans = _paragraph(conn, citing_path, opinion, number, text)
            row = _masked_row(
                report,
                path=citing_path,
                opinion=opinion,
                as_of=as_of,
                quality=quality,
                text=paragraph_text,
                spans=spans,
                gold=gold,
                frequencies=frequencies,
                source="paragraph",
                paragraph=number,
                window=None,
                snapshot_id=snapshot_id,
            )
            if row:
                rows.append(row)
                report.cases_by_source["paragraph"] += 1

    for citing_path, opinion, as_of, quality in _unnumbered(conn):
        text = clean_text_path(data_home, citing_path).read_text(encoding="utf-8")
        start_offset = judgment_start(text)
        if citing_path not in counted_unnumbered:
            counted_unnumbered.add(citing_path)
            if start_offset is None:
                report.unnumbered_without_start += 1
            else:
                report.unnumbered_with_start += 1
        citations = _citations(conn, citing_path, opinion)
        if start_offset is not None:
            report.before_start_line += sum(
                1 for c in citations if c.cited_path is not None and c.start < start_offset
            )
        for start, end in _body_windows(conn, citing_path, opinion):
            if start_offset is not None and start < start_offset:
                continue
            in_window = [c for c in citations if start <= c.start < end]
            gold = _gold([c.gold_row() for c in _resolved(in_window)], as_of, report)
            if not gold:
                continue
            # A span cut by either window edge is masked in this window too (verification 1b).
            spans = [
                (max(c.start, start) - start, min(c.end, end) - start)
                for c in citations
                if c.start < end and c.end > start
            ]
            row = _masked_row(
                report,
                path=citing_path,
                opinion=opinion,
                as_of=as_of,
                quality=quality,
                text=text[start:end],
                spans=spans,
                gold=gold,
                frequencies=frequencies,
                source="window",
                paragraph=None,
                window=(start, end),
                snapshot_id=snapshot_id,
            )
            if row:
                rows.append(row)
                report.cases_by_source["window"] += 1

    report.cases = len(rows)
    with conn.transaction():
        # `case_id` is stable across Snapshots (story 19), so an older run's row has the same primary
        # key. Rebuild the whole table: keeping another Snapshot's rows would collide or leave stale cases.
        conn.execute("DELETE FROM masked_cases")
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO masked_cases (case_id, citing_path, opinion, paragraph, as_of_date, query,"
                " gold, text_quality, snapshot_id, masker_version, source, window_start, window_end)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                rows,
            )
    return report


def _frequencies(conn: psycopg.Connection) -> dict[str, int]:
    """Document frequencies of every indexed term, computed once per `mask` run by `chunk`."""
    if not terms.total_documents(conn):
        raise LookupError("no chunks for the term frequencies; run chunk before mask")
    return terms.all_document_frequencies(conn)


def _masked_row(
    report: MaskReport,
    *,
    path: str,
    opinion: int,
    as_of,
    quality,
    text: str,
    spans: list[tuple[int, int]],
    gold: dict[str, dict],
    frequencies: dict[str, int],
    source: str,
    paragraph: int | None,
    window: tuple[int, int] | None,
    snapshot_id: str,
) -> tuple | None:
    names = tuple(n for g in gold.values() for n in g["names"])
    result = mask(
        text,
        spans,
        Gold(
            names=names,
            citations=tuple(c for g in gold.values() for c in g["citations"]),
            distinctive=distinctive_words(names, frequencies),
            near_marker=near_marker_words(names, frequencies),
        ),
    )
    if isinstance(result, Dropped):
        report.dropped[result.reason] += 1
        if result.reason == "leak_name":
            if result.detail == "word":
                report.dropped_by_word += 1
            elif result.detail == "near_marker":
                report.dropped_by_near_marker += 1
            else:
                report.dropped_by_whole_name += 1
        report.gold_dropped += len(gold)
        return None
    report.gold_judgments += len(gold)
    if paragraph is not None:
        key, offsets = case_id(path, opinion, paragraph), (None, None)
    else:
        if window is None:
            raise ValueError("a window case needs its offsets")
        key, offsets = window_case_id(path, opinion, window[0]), window
    return (
        key,
        path,
        opinion,
        paragraph,
        as_of,
        result.query,
        sorted(gold),
        quality,
        snapshot_id,
        MASKER_VERSION,
        source,
        offsets[0],
        offsets[1],
    )


def _links_by_judgment(conn: psycopg.Connection):
    """(citing path, its Decision date, Text quality, {(opinion, number): [cited Judgment rows]}),
    for each Citing Judgment that has a Resolved Citation in a numbered paragraph."""
    cursor = conn.execute(
        "SELECT DISTINCT c.citing_path, c.opinion, c.paragraph, c.cited_path, j.decision_date,"
        " j.text_quality,"
        " k.decision_date, k.clean_text_sha256 IS NOT NULL, k.petitioner, k.respondent, k.citation"
        " FROM citations c JOIN judgments j ON j.path = c.citing_path"
        " JOIN judgments k ON k.path = c.cited_path"
        " WHERE c.paragraph IS NOT NULL AND c.cited_path IS NOT NULL"
        " ORDER BY c.citing_path, c.opinion, c.paragraph, c.cited_path"
    )
    current: str | None = None
    links: dict[tuple[int, int], list[tuple]] = defaultdict(list)
    head: tuple = ()
    for path, opinion, number, cited, as_of, quality, *rest in cursor:
        if current is not None and path != current:
            yield (*head, links)
            links = defaultdict(list)
        current, head = path, (path, as_of, quality)
        links[(opinion, number)].append((cited, *rest))
    if current is not None:
        yield (*head, links)


def _unnumbered(conn: psycopg.Connection):
    """(path, Opinion, Decision date, Text quality) for each Judgment with no numbered paragraphs that
    has a Resolved Citation in its unnumbered block."""
    return conn.execute(
        "SELECT DISTINCT c.citing_path, c.opinion, j.decision_date, j.text_quality"
        " FROM citations c JOIN judgments j ON j.path = c.citing_path"
        " WHERE c.paragraph IS NULL AND c.cited_path IS NOT NULL"
        " AND NOT EXISTS (SELECT 1 FROM paragraphs p WHERE p.path = c.citing_path AND p.number IS NOT NULL)"
        " ORDER BY c.citing_path, c.opinion"
    ).fetchall()


def _body_windows(conn: psycopg.Connection, path: str, opinion: int) -> list[tuple[int, int]]:
    """The body windows of `chunk`, so a query covers exactly one index chunk."""
    return conn.execute(
        "SELECT char_start, char_end FROM chunks"
        " WHERE path = %s AND opinion = %s AND section = 'body' AND paragraph IS NULL"
        " AND chunker_version = %s ORDER BY ordinal",
        [path, opinion, CHUNKER_VERSION],
    ).fetchall()


def _citations(conn: psycopg.Connection, path: str, opinion: int) -> list[CitationRow]:
    """Every Citation span of the Opinion, resolved or not, with the Resolved Judgment's metadata."""
    return [
        CitationRow(*row)
        for row in conn.execute(
            "SELECT c.cited_path, k.decision_date, k.clean_text_sha256 IS NOT NULL, k.petitioner,"
            " k.respondent, k.citation, c.char_start, c.char_end"
            " FROM citations c LEFT JOIN judgments k ON k.path = c.cited_path"
            " WHERE c.citing_path = %s AND c.opinion = %s ORDER BY c.char_start",
            [path, opinion],
        )
    ]


def _resolved(window_citations: list[CitationRow]) -> list[CitationRow]:
    """One row per cited Judgment in the window: `_gold` counts cited Judgments, not mentions."""
    found: dict[str, CitationRow] = {}
    for row in window_citations:
        if row.cited_path is not None:
            found.setdefault(row.cited_path, row)
    return list(found.values())


def _gold(cited: list[tuple], as_of, report: MaskReport) -> dict[str, dict]:
    gold: dict[str, dict] = {}
    no_date = False
    for path, decided, has_text, petitioner, respondent, citation in cited:
        if not has_text:
            continue  # counted in the report by decade of the Cited Judgment
        if as_of is None or decided is None:
            no_date = True
        elif decided >= as_of:
            report.excluded["cited_not_earlier"] += 1
        else:
            gold[path] = {
                "names": [n for n in (petitioner, respondent) if n],
                "citations": [citation] if citation else [],
            }
    if no_date:
        report.no_date_cases += 1
        return {}  # story 9: no date on the Citing or a Gold Judgment leaves out the whole case
    return gold


def _paragraph(
    conn: psycopg.Connection, path: str, opinion: int, number: int, text: str
) -> tuple[str, list[tuple[int, int]]]:
    """The paragraph's text and its Citation spans, as offsets into that text. A number that appears
    in several rows of one Opinion gives all of them, joined by a newline."""
    pieces: list[str] = []
    spans: list[tuple[int, int]] = []
    shift = 0
    rows = conn.execute(
        "SELECT char_start, char_end FROM paragraphs WHERE path = %s AND opinion = %s AND number = %s"
        " ORDER BY ordinal",
        [path, opinion, number],
    ).fetchall()
    for start, end in rows:
        pieces.append(text[start:end])
        spans += [
            (max(s, start) - start + shift, min(e, end) - start + shift)
            for s, e in conn.execute(
                "SELECT char_start, char_end FROM citations WHERE citing_path = %s AND opinion = %s"
                " AND paragraph = %s AND char_start < %s AND char_end > %s",
                [path, opinion, number, end, start],
            )
        ]
        shift += end - start + 1
    return "\n".join(pieces), spans
