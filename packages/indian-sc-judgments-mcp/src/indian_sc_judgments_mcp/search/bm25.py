"""BM25 search over chunks, with the strict date filter (ticket 09).

The index is ParadeDB's `pg_search` BM25 index on `chunks.text` (migration 0014). The query removes
English stop words and searches the rest as a disjunction, so every term can contribute. A setting
can keep only the `max_terms` rarest terms (highest IDF); it is off by default. A user without a
model gets this channel, so it needs no model (PRD G7).
"""

from __future__ import annotations

import datetime as dt
import math
import re

import psycopg

from indian_sc_judgments_mcp.search.result import ChunkHit

# A small English list. "under", "over" and legal words such as "section" stay: they can select a
# passage. The marker is removed before tokenising because it is the same in every query.
STOP_WORDS = frozenset(
    """
    a about above after again against all am an and any are as at be because been before being
    below between both but by can could did do does doing down during each few for from further
    had has have having he her here hers herself him himself his how i if in into is it its itself
    just me more most my myself no nor not now of off on once only or other our ours ourselves out
    over own same she should so some such than that the their theirs them themselves then there
    these they this those through to too until up very was we were what when where which while
    who whom why will with would you your yours yourself yourselves
    """.split()  # noqa: SIM905
)
_WORD = re.compile(r"\b[\w'-]+\b", re.U)
_DEFAULT_LIMIT = 50


def query_terms(
    query: str,
    *,
    max_terms: int | None = None,
    document_frequency: dict[str, int] | None = None,
    total_documents: int | None = None,
) -> list[str]:
    """The terms of `query`, without stop words, in order and without duplicates. With `max_terms`
    and document frequencies, keep the terms with the highest IDF."""
    terms = [
        word.lower()
        for word in _WORD.findall(query.replace("[CITATION]", " "))
        if word.lower() not in STOP_WORDS and len(word) > 1
    ]
    unique = list(dict.fromkeys(terms))
    if not max_terms or not document_frequency or len(unique) <= max_terms:
        return unique
    total = total_documents or max(document_frequency.values(), default=1)
    order = {term: i for i, term in enumerate(unique)}
    rare = sorted(
        unique,
        key=lambda t: (
            -(math.log((total + 1) / (document_frequency.get(t, 0) + 1)) + 1),
            order[t],
        ),
    )
    return rare[:max_terms]


def search(
    conn: psycopg.Connection,
    query: str,
    as_of_date: dt.date,
    *,
    limit: int = _DEFAULT_LIMIT,
    max_terms: int | None = None,
) -> list[ChunkHit]:
    """The best `limit` chunks decided strictly before `as_of_date`, by BM25 score."""
    stats = _idf_stats(conn, bool(max_terms))
    terms = query_terms(
        query,
        max_terms=max_terms,
        document_frequency=stats[0] if stats else None,
        total_documents=stats[1] if stats else None,
    )
    if not terms:
        return []
    rows = conn.execute(
        "SELECT chunk_id, path, opinion, paragraph, section, text, decision_date,"
        " pdb.score(chunk_id) AS score"
        " FROM chunks"
        " WHERE text ||| %s AND decision_date IS NOT NULL AND decision_date < %s"
        " ORDER BY score DESC, chunk_id"
        " LIMIT %s",
        [" ".join(terms), as_of_date, limit],
    ).fetchall()
    return [ChunkHit(*row) for row in rows]


def _idf_stats(
    conn: psycopg.Connection, wanted: bool
) -> tuple[dict[str, int], int] | None:
    """Document frequency of every indexed term, computed only when the IDF setting is on."""
    if not wanted:
        return None
    rows = conn.execute(
        "SELECT word, ndoc FROM ts_stat(%s)",
        ["SELECT to_tsvector('simple', text) FROM chunks"],
    ).fetchall()
    (total,) = conn.execute("SELECT count(*) FROM chunks").fetchone()
    return {word: ndoc for word, ndoc in rows}, total
