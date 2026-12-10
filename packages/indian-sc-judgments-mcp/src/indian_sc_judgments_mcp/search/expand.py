"""Graph expansion: add the Judgments linked to the top 10 after fusion (ticket 14).

The citation graph is read in both directions. An added Judgment must be decided strictly before
`as_of_date`, so the Citing Judgment's own date rule holds here too. Each neighbour's score is the
number of the top 10 that link to it. The best 20 join the pool of 50 before the reranker.
"""

from __future__ import annotations

import datetime as dt

import psycopg

from indian_sc_judgments_mcp.search.result import JudgmentHit

_TOP = 10
_MAX_ADDED = 20
_POOL = 50


def expand(
    conn: psycopg.Connection,
    judgments: list[JudgmentHit],
    as_of_date: dt.date,
    *,
    top_n: int = _TOP,
    max_added: int = _MAX_ADDED,
    pool_size: int = _POOL,
    embedded_only: bool = False,
) -> list[JudgmentHit]:
    """The fused pool plus up to `max_added` linked Judgments, still at most `pool_size` Judgments.
    With `embedded_only`, an added Judgment must have embedded chunks (verification 1, fix 4)."""
    top = [j.path for j in judgments[:top_n]]
    if not top:
        return judgments
    already = [j.path for j in judgments]
    rows = conn.execute(
        "WITH top_paths AS (SELECT unnest(%s::text[]) AS path),"
        " links AS ("
        "   SELECT c.citing_path AS from_path, c.cited_path AS neighbour FROM citations c"
        "   JOIN top_paths t ON t.path = c.citing_path WHERE c.cited_path IS NOT NULL"
        "   UNION"
        "   SELECT c.cited_path AS from_path, c.citing_path AS neighbour FROM citations c"
        "   JOIN top_paths t ON t.path = c.cited_path"
        " )"
        " SELECT l.neighbour, count(DISTINCT l.from_path) FROM links l"
        " JOIN judgments j ON j.path = l.neighbour"
        " WHERE j.decision_date IS NOT NULL AND j.decision_date < %s"
        " AND NOT (l.neighbour = ANY(%s))"
        " GROUP BY l.neighbour ORDER BY count(*) DESC, l.neighbour LIMIT %s",
        [top, as_of_date, already, max_added],
    ).fetchall()
    added: list[JudgmentHit] = []
    for path, links in rows:
        chunks = _chunks(conn, path, as_of_date, embedded_only)
        if chunks:
            added.append(JudgmentHit(path, float(links), tuple(chunks)))
    keep = max(0, pool_size - len(added))
    return list(judgments[:keep]) + added


def _chunks(conn, path: str, as_of_date: dt.date, embedded_only: bool = False) -> list:
    rows = conn.execute(
        "SELECT chunk_id, path, opinion, paragraph, section, text, decision_date, 0.0"
        " FROM chunks WHERE path = %s AND decision_date IS NOT NULL AND decision_date < %s"
        + (
            " AND EXISTS (SELECT 1 FROM chunk_vectors v WHERE v.chunk_id = chunks.chunk_id)"
            if embedded_only
            else ""
        )
        + " ORDER BY ordinal LIMIT 3",
        [path, as_of_date],
    ).fetchall()
    from indian_sc_judgments_mcp.search.result import ChunkHit

    return [ChunkHit(*row) for row in rows]
