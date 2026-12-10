"""The exact-match channel: citation strings and statute-section keys in the query (ticket 12).

A citation string in the query is parsed with the package's own extractor and resolved against the
Judgment metadata. Its Judgment's chunks rank first, if the Judgment was decided before `as_of_date`.
A statute mention becomes a section key (`crpc-1973:438`); chunks that store that key follow. A query
with neither returns nothing, not an error.
"""

from __future__ import annotations

import datetime as dt

import psycopg

from indian_sc_judgments_mcp.citations.extract import Citation, parse_judgment
from indian_sc_judgments_mcp.corpus.parse import Opinion, Paragraph
from indian_sc_judgments_mcp.search.result import ChunkHit
from indian_sc_judgments_mcp.search.section_keys import section_keys

_DEFAULT_LIMIT = 50
_CHUNKS_PER_JUDGMENT = 3


def search(
    conn: psycopg.Connection,
    query: str,
    as_of_date: dt.date,
    *,
    limit: int = _DEFAULT_LIMIT,
    embedded_only: bool = False,
) -> list[ChunkHit]:
    """Citation strings and statute-section keys in the query. With `embedded_only`, only chunks
    that have a vector can match (verification 1, fix 4)."""
    hits: list[ChunkHit] = []
    for citation in _citations(query):
        path = _resolve(conn, citation, as_of_date)
        if path:
            hits += _chunks_for(conn, path, as_of_date, _CHUNKS_PER_JUDGMENT, embedded_only)
    keys = section_keys(query)
    if keys:
        hits += _chunks_for_keys(conn, keys, as_of_date, limit, embedded_only)
    return _dedupe(hits)[:limit]


def _citations(query: str) -> list[Citation]:
    opinions = [Opinion(1, None, 0, len(query))]
    paragraphs = [Paragraph(1, None, 0, len(query), query, 1)]
    return [
        c
        for c in parse_judgment(query, opinions, paragraphs).citations
        if c.reporter is not None and c.page is not None
    ]


def _resolve(conn: psycopg.Connection, citation: Citation, as_of_date: dt.date) -> str | None:
    rows = (
        _resolve_insc(conn, citation, as_of_date)
        if citation.reporter == "INSC"
        else _resolve_scr(conn, citation, as_of_date)
    )
    return rows[0][0] if len(rows) == 1 else None


def _resolve_insc(conn, citation: Citation, as_of_date: dt.date) -> list[tuple]:
    return conn.execute(
        "SELECT path FROM judgments"
        " WHERE (upper(replace(case_id, ' ', '')) = %s OR upper(replace(nc_display, ' ', '')) = %s)"
        " AND decision_date IS NOT NULL AND decision_date < %s",
        [citation.canon.replace(" ", ""), citation.canon.replace(" ", ""), as_of_date],
    ).fetchall()


def _resolve_scr(conn, citation: Citation, as_of_date: dt.date) -> list[tuple]:
    params: list[object] = [citation.year, citation.page, as_of_date]
    volume = "" if citation.volume is None else " AND m[3]::int = %s"
    supp = " AND m[2] IS NOT NULL" if citation.supp else ""
    if citation.volume is not None:
        params.insert(2, citation.volume)
    return conn.execute(
        "WITH scr AS ("
        " SELECT path, decision_date, regexp_match(citation,"
        r" '^\[(\d{4})\]\s*(SUPP\.\s*)?(\d+)?\s*S\.C\.R\.\s*(\d+)') AS m"
        " FROM judgments WHERE citation IS NOT NULL)"
        " SELECT path FROM scr WHERE m IS NOT NULL AND m[1]::int = %s AND m[4]::int = %s"
        + volume
        + supp
        + " AND decision_date IS NOT NULL AND decision_date < %s",
        params,
    ).fetchall()


def _chunks_for(
    conn, path: str, as_of_date: dt.date, limit: int, embedded_only: bool = False
) -> list[ChunkHit]:
    rows = conn.execute(
        "SELECT chunk_id, path, opinion, paragraph, section, text, decision_date, 1.0"
        " FROM chunks WHERE path = %s AND decision_date IS NOT NULL AND decision_date < %s"
        + (
            " AND EXISTS (SELECT 1 FROM chunk_vectors v WHERE v.chunk_id = chunks.chunk_id)"
            if embedded_only
            else ""
        )
        + " ORDER BY ordinal LIMIT %s",
        [path, as_of_date, limit],
    ).fetchall()
    return [ChunkHit(*row) for row in rows]


def _chunks_for_keys(
    conn, keys: list[str], as_of_date: dt.date, limit: int, embedded_only: bool = False
) -> list[ChunkHit]:
    rows = conn.execute(
        "SELECT chunk_id, path, opinion, paragraph, section, text, decision_date, 0.5"
        " FROM chunks WHERE section_keys && %s::text[]"
        " AND decision_date IS NOT NULL AND decision_date < %s"
        + (
            " AND EXISTS (SELECT 1 FROM chunk_vectors v WHERE v.chunk_id = chunks.chunk_id)"
            if embedded_only
            else ""
        )
        + " ORDER BY path, ordinal LIMIT %s",
        [keys, as_of_date, limit],
    ).fetchall()
    return [ChunkHit(*row) for row in rows]


def _dedupe(hits: list[ChunkHit]) -> list[ChunkHit]:
    seen: set[str] = set()
    found: list[ChunkHit] = []
    for hit in hits:
        if hit.chunk_id not in seen:
            seen.add(hit.chunk_id)
            found.append(hit)
    return found
