"""Build and index the `chunks` table (tickets 07-08).

The pure chunker is `search.chunk`; this module reads the cleaned text and paragraph offsets of each
Judgment, stores the chunks in Postgres, and rebuilds them in one transaction. A rerun keeps the
vector of every chunk whose text and chunker version did not change. It also keeps vectors across a
Snapshot change, because `chunk_id` depends on the chunk's place and text, not on the Snapshot. The
vectors live in `chunk_vectors`; a changed or deleted chunk loses its vector there.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

import psycopg

from indian_sc_judgments_mcp.corpus.structure import clean_text_path
from indian_sc_judgments_mcp.search import terms
from indian_sc_judgments_mcp.search.chunk import CHUNKER_VERSION, Chunk, ParagraphSpan, chunk_judgment
from indian_sc_judgments_mcp.search.section_keys import section_keys


@dataclass
class ChunkReport:
    snapshot_id: str
    judgments: int = 0
    chunks: int = 0
    errors: dict[str, str] = field(default_factory=dict)


_COLUMNS = (
    "chunk_id",
    "path",
    "opinion",
    "ordinal",
    "paragraph",
    "section",
    "char_start",
    "char_end",
    "text",
    "decision_date",
    "section_keys",
    "chunker_version",
    "snapshot_id",
)


def build_chunks(conn: psycopg.Connection, *, data_home: Path, snapshot_id: str | None = None) -> ChunkReport:
    """Replace the chunks of the latest Snapshot (or `snapshot_id`) with chunks from the cleaned text."""
    snapshot_id = snapshot_id or _latest_snapshot(conn)
    report = ChunkReport(snapshot_id)
    with conn.transaction():
        # Materialise before COPY: a query on the same connection while COPY is open deadlocks.
        paragraph_rows = list(_paragraphs(conn))
        conn.execute(
            "CREATE TEMP TABLE new_chunks (chunk_id text PRIMARY KEY, path text, opinion smallint,"
            " ordinal integer, paragraph integer, section text, char_start integer, char_end integer,"
            " text text, decision_date date, section_keys text, chunker_version text, snapshot_id text)"
            " ON COMMIT DROP"
        )
        with conn.cursor() as cur, cur.copy(f"COPY new_chunks ({', '.join(_COLUMNS)}) FROM STDIN") as copy:
            for path, decision_date, spans in paragraph_rows:
                try:
                    text = clean_text_path(data_home, path).read_text(encoding="utf-8")
                except FileNotFoundError as missing:
                    report.errors[path] = f"no cleaned text at {missing.filename}"
                    continue
                chunks = _deduplicated(chunk_judgment(text, spans), path)
                for chunk in chunks:
                    copy.write_row(_row(chunk, path, decision_date, snapshot_id))
                    report.chunks += 1
                report.judgments += 1

        # A vector stays only while the text and the chunker version stay the same.
        conn.execute(
            "DELETE FROM chunk_vectors v USING chunks c, new_chunks n"
            " WHERE v.chunk_id = c.chunk_id AND c.chunk_id = n.chunk_id"
            " AND (c.text IS DISTINCT FROM n.text OR c.chunker_version IS DISTINCT FROM n.chunker_version)"
        )
        conn.execute(
            "DELETE FROM chunks WHERE NOT EXISTS"
            " (SELECT 1 FROM new_chunks n WHERE n.chunk_id = chunks.chunk_id)"
        )
        conn.execute(
            f"INSERT INTO chunks ({', '.join(_COLUMNS)})"
            " SELECT"
            " n.chunk_id, n.path, n.opinion, n.ordinal, n.paragraph, n.section, n.char_start,"
            " n.char_end, n.text, n.decision_date,"
            " CASE WHEN n.section_keys = '' THEN '{}'::text[]"
            " ELSE string_to_array(n.section_keys, ',') END,"
            " n.chunker_version, n.snapshot_id FROM new_chunks n"
            " ON CONFLICT (chunk_id) DO UPDATE SET "
            + ", ".join(f"{c} = EXCLUDED.{c}" for c in _COLUMNS if c not in ("chunk_id", "text"))
        )
        terms.rebuild(conn)
    return report


def _row(chunk: Chunk, path: str, decision_date: dt.date | None, snapshot_id: str) -> tuple:
    return (
        chunk.chunk_id(path),
        path,
        chunk.opinion,
        chunk.ordinal,
        chunk.paragraph,
        chunk.section,
        chunk.start,
        chunk.end,
        chunk.text,
        decision_date,
        ",".join(section_keys(chunk.text)),
        CHUNKER_VERSION,
        snapshot_id,
    )


def _deduplicated(chunks: Iterable[Chunk], path: str) -> list[Chunk]:
    found: dict[str, Chunk] = {}
    for chunk in chunks:
        found.setdefault(chunk.chunk_id(path), chunk)
    return list(found.values())


def _latest_snapshot(conn: psycopg.Connection) -> str:
    row = conn.execute("SELECT snapshot_id FROM snapshots ORDER BY fetched_at DESC LIMIT 1").fetchone()
    if row is None:
        raise LookupError("no Snapshot yet; run ingest")
    return row[0]


def _paragraphs(conn: psycopg.Connection):
    """(path, Decision date, paragraph spans), for each cleaned Judgment in path order."""
    cursor = conn.execute(
        "SELECT p.path, j.decision_date, p.ordinal, p.number, p.opinion, p.char_start, p.char_end"
        " FROM paragraphs p JOIN judgments j ON j.path = p.path"
        " WHERE j.clean_text_sha256 IS NOT NULL ORDER BY p.path, p.ordinal"
    )
    current: str | None = None
    decision_date: dt.date | None = None
    spans: list[ParagraphSpan] = []
    for path, date, ordinal, number, opinion, start, end in cursor:
        if current is not None and path != current:
            yield current, decision_date, spans
            spans = []
        current, decision_date = path, date
        spans.append(ParagraphSpan(ordinal, number, opinion, start, end))
    if current is not None:
        yield current, decision_date, spans
