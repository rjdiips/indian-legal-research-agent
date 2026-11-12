"""Graph queries over the `citations` table (spec "Graph query contract"). The Day 9 MCP server wraps
them. Results are grouped by Judgment, so several Citations from one Judgment show once."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from indian_sc_judgments_mcp.corpus.structure import clean_text_path


@dataclass(frozen=True)
class Place:
    """One Citation: its text and place in the Citing Judgment's cleaned text, and how it was resolved."""

    raw: str
    opinion: int
    paragraph: int | None
    char_start: int
    char_end: int
    method: str


@dataclass(frozen=True)
class CitationGroup:
    """The Citations between the queried Judgment and one other: Cited for `out`, Citing for `in`."""

    path: str
    decision_date: dt.date | None
    citations: tuple[Place, ...]


@dataclass(frozen=True)
class Citations:
    judgments: tuple[CitationGroup, ...]
    undated: int  # Citing Judgments left out because they have no Decision date


def _date_rule(as_of_date: dt.date | None) -> str:
    """SQL for the `as_of_date` rule on Citing Judgment `j`: decided on or before it; no date never counts."""
    return "" if as_of_date is None else " AND j.decision_date <= %(as_of)s"


def _undated(conn, where: str, params: dict, as_of_date: dt.date | None) -> int:
    if as_of_date is None:
        return 0
    sql = (
        "SELECT count(DISTINCT c.citing_path) FROM citations c JOIN judgments j ON j.path = c.citing_path"
        f" {where} AND j.decision_date IS NULL"
    )
    return conn.execute(sql, params).fetchone()[0]


def get_citations(
    conn, id: str, direction: Literal["out", "in"], as_of_date: dt.date | None = None
) -> Citations:
    """`out`: the cases Judgment `id` cites. `in`: the Judgments that cite case `id`. Only Resolved
    Citations count, and only those whose Citing Judgment was decided on or before `as_of_date`."""
    if direction not in ("out", "in"):
        raise ValueError(f"direction must be 'out' or 'in', not {direction!r}")
    mine, other = ("citing_path", "cited_path") if direction == "out" else ("cited_path", "citing_path")
    where = f"WHERE c.{mine} = %(id)s AND c.cited_path IS NOT NULL"
    params = {"id": id, "as_of": as_of_date}
    rows = conn.execute(
        f"SELECT c.{other}, g.decision_date,"
        " c.raw, c.opinion, c.paragraph, c.char_start, c.char_end, c.method"
        " FROM citations c JOIN judgments j ON j.path = c.citing_path"
        f" JOIN judgments g ON g.path = c.{other} {where}{_date_rule(as_of_date)}"
        f" ORDER BY c.{other}, c.char_start",
        params,
    ).fetchall()
    groups: dict[tuple[str, dt.date | None], list[Place]] = {}
    for path, date, *place in rows:
        groups.setdefault((path, date), []).append(Place(*place))
    return Citations(
        tuple(CitationGroup(p, d, tuple(c)) for (p, d), c in groups.items()),
        _undated(conn, where, params, as_of_date),
    )


@dataclass(frozen=True)
class Treatment:
    label: str  # followed | distinguished | doubted | overruled | neutral
    source: str  # pattern | decision_model | human
    sentence: str | None  # the Treatment sentence; None for `neutral`
    raw: str  # the Citation the Treatment belongs to, as written


@dataclass(frozen=True)
class TreatmentGroup:
    """The Treatments one Citing Judgment gave the case."""

    path: str
    decision_date: dt.date | None
    treatments: tuple[Treatment, ...]


@dataclass(frozen=True)
class Treatments:
    judgments: tuple[TreatmentGroup, ...]
    undated: int  # Citing Judgments left out because they have no Decision date
    unknown: bool  # no non-`neutral` Treatment: the case's standing is unknown, never "good law"


def get_treatment(conn, id: str, as_of_date: dt.date | None = None, *, data_home: Path) -> Treatments:
    """The Treatments of case `id` by Citing Judgments decided on or before `as_of_date`. The Treatment
    sentence is read from the Citing Judgment's cleaned text file under `data_home`."""
    where = "WHERE c.cited_path = %(id)s"
    params = {"id": id, "as_of": as_of_date}
    rows = conn.execute(
        "SELECT c.citing_path, j.decision_date, t.label, t.source, t.char_start, t.char_end, c.raw"
        " FROM treatments t JOIN citations c ON c.id = t.citation_id"
        " JOIN judgments j ON j.path = c.citing_path"
        f" {where}{_date_rule(as_of_date)} ORDER BY c.citing_path, c.char_start, t.source",
        params,
    ).fetchall()
    groups: dict[tuple[str, dt.date | None], list[Treatment]] = {}
    texts: dict[str, str] = {}
    for path, date, label, source, start, end, raw in rows:
        sentence = None
        if start is not None:
            if path not in texts:
                texts[path] = clean_text_path(data_home, path).read_text(encoding="utf-8")
            sentence = texts[path][start:end]
        groups.setdefault((path, date), []).append(Treatment(label, source, sentence, raw))
    return Treatments(
        tuple(TreatmentGroup(p, d, tuple(t)) for (p, d), t in groups.items()),
        _undated(conn, where, params, as_of_date),
        all(r[2] == "neutral" for r in rows),
    )
