"""Dense search over `chunks.embedding` with HNSW and the strict date filter (ticket 11).

The vector is `bge-m3`, `halfvec(1024)`. HNSW uses m 16, ef_construction 64 and ef_search 100.
`hnsw.iterative_scan = relaxed_order` lets a strict date filter still fill the result list.
`exact=True` turns the index off and gives the true nearest chunks, for the HNSW recall check.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Sequence

import psycopg

from indian_sc_judgments_mcp.search.result import ChunkHit

_DEFAULT_LIMIT = 50


def build_index(conn: psycopg.Connection) -> None:
    """Build the HNSW index. `embed` calls this at the end of its first complete run."""
    conn.execute(
        "CREATE INDEX IF NOT EXISTS chunks_hnsw_idx ON chunks USING hnsw (embedding halfvec_cosine_ops)"
        " WITH (m = 16, ef_construction = 64) WHERE embedding IS NOT NULL"
    )


def search(
    conn: psycopg.Connection,
    vector: Sequence[float] | str,
    as_of_date: dt.date,
    *,
    limit: int = _DEFAULT_LIMIT,
    exact: bool = False,
) -> list[ChunkHit]:
    """The nearest `limit` chunks decided strictly before `as_of_date`."""
    literal = _literal(vector)
    with conn.transaction():
        conn.execute("SET LOCAL hnsw.ef_search = 100")
        conn.execute("SET LOCAL hnsw.iterative_scan = relaxed_order")
        if exact:
            conn.execute("SET LOCAL enable_indexscan = off")
            conn.execute("SET LOCAL enable_bitmapscan = off")
        rows = conn.execute(
            "SELECT chunk_id, path, opinion, paragraph, section, text, decision_date,"
            " embedding <=> %s::halfvec AS distance"
            " FROM chunks"
            " WHERE embedding IS NOT NULL AND decision_date IS NOT NULL AND decision_date < %s"
            " ORDER BY distance, chunk_id"
            " LIMIT %s",
            [literal, as_of_date, limit],
        ).fetchall()
    return [ChunkHit(*row[:7], 1.0 - float(row[7])) for row in rows]


def _literal(vector: Sequence[float] | str) -> str:
    if isinstance(vector, str):
        return vector
    return "[" + ",".join(f"{float(x):.6g}" for x in vector) + "]"
