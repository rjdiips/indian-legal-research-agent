"""Index terms and cached document frequencies (verification 1, fix 7).

`pdb.unicode_words` is the BM25 index's tokenizer: it splits on Unicode word boundaries and
lowercases. Query terms and name words go through it, so they match the indexed terms exactly
(`bank's` is one token, `co-operative` is two). `chunk` rebuilds `chunk_terms` and `chunk_stats`
with the chunks, so BM25's IDF setting and the masker read frequencies from one cheap source
instead of scanning every chunk on every query.
"""

from __future__ import annotations

from collections.abc import Iterable

import psycopg


def tokenize(conn: psycopg.Connection, text: str) -> list[str]:
    """The index's tokens of `text`, in order, as the BM25 index would see them."""
    return list(conn.execute("SELECT %s::pdb.unicode_words::text[]", [text]).fetchone()[0])


def document_frequencies(conn: psycopg.Connection, terms: Iterable[str]) -> dict[str, int]:
    """Chunks that hold each term, for the terms that are indexed. Other terms are absent."""
    wanted = sorted(set(terms))
    if not wanted:
        return {}
    rows = conn.execute("SELECT term, ndoc FROM chunk_terms WHERE term = ANY(%s)", [wanted]).fetchall()
    return dict(rows)


def all_document_frequencies(conn: psycopg.Connection) -> dict[str, int]:
    """Every indexed term's document frequency, for a caller that needs many words at once."""
    return dict(conn.execute("SELECT term, ndoc FROM chunk_terms").fetchall())


def total_documents(conn: psycopg.Connection) -> int:
    """The number of chunks in the BM25 index."""
    row = conn.execute("SELECT total_documents FROM chunk_stats").fetchone()
    return int(row[0]) if row else 0


def rebuild(conn: psycopg.Connection) -> None:
    """Rebuild the cached frequencies from `chunks`, with the index's tokenizer."""
    conn.execute("TRUNCATE chunk_terms")
    conn.execute(
        "INSERT INTO chunk_terms (term, ndoc)"
        " SELECT term, count(*) FROM ("
        "  SELECT DISTINCT chunk_id, term FROM chunks,"
        "  LATERAL unnest(text::pdb.unicode_words::text[]) AS t(term)"
        " ) s GROUP BY term"
    )
    conn.execute("DELETE FROM chunk_stats")
    conn.execute("INSERT INTO chunk_stats (total_documents) SELECT count(*) FROM chunks")
