"""The dense channel and its HNSW index on a fixture corpus in Postgres (ticket 11). Small fixed
vectors stand in for the model, so these tests need no GPU or downloaded weights."""

import datetime as dt
import math

import pytest
from test_cite import CITING, _corpus

from indian_sc_judgments_mcp.search.dense import build_index, search
from legal_agent.db.migrate import MIGRATIONS_DIR, migrate

pytestmark = pytest.mark.integration

TEXT = "A v. B\nThe Judgment of the Court was delivered by X, J.\n1. A paragraph.\n"


@pytest.fixture
def home(conn, tmp_path):
    home = _corpus(conn, tmp_path, {CITING: TEXT}, {}, own={CITING: dict(decision_date=dt.date(2000, 1, 1))})
    migrate(conn, MIGRATIONS_DIR)
    return home


def _insert_vectors(conn, count: int, *, start_day: int = 0) -> list[int]:
    conn.execute(
        "INSERT INTO chunks (chunk_id, path, opinion, ordinal, paragraph, section, char_start,"
        " char_end, text, decision_date, section_keys, chunker_version, snapshot_id)"
        " SELECT 'c' || i, %s, 1, i, i, 'body', 0, 1, 'paragraph ' || i,"
        " date '2000-01-01' + %s + i, '{}', '1', (SELECT snapshot_id FROM snapshots LIMIT 1)"
        " FROM generate_series(1, %s) i",
        [CITING, start_day, count],
    )
    conn.execute(
        "INSERT INTO chunk_vectors (chunk_id, embedding, embed_model, chunker_version)"
        " SELECT 'c' || i,"
        " (SELECT array_agg(((i * 31 + d) %% 17)::float4 / 17)::halfvec(1024)"
        "  FROM generate_series(1, 1024) d),"
        " 'fake', '1'"
        " FROM generate_series(1, %s) i",
        [count],
    )
    return list(range(1, count + 1))


def test_hnsw_returns_fifty_under_a_strict_date_filter(conn, home):
    _insert_vectors(conn, 300)
    build_index(conn)
    query = conn.execute("SELECT embedding::text FROM chunk_vectors WHERE chunk_id = 'c1'").fetchone()[0]

    hits = search(conn, query, dt.date(2000, 3, 1), limit=50)

    assert len(hits) == 50
    assert all(h.decision_date < dt.date(2000, 3, 1) for h in hits)
    assert all(h.path == CITING for h in hits)


def test_exact_mode_gives_the_true_nearest_chunks(conn, home):
    _insert_vectors(conn, 20)
    build_index(conn)
    query = conn.execute("SELECT embedding::text FROM chunk_vectors WHERE chunk_id = 'c1'").fetchone()[0]
    vectors = {
        chunk_id: _parse(text)
        for chunk_id, text in conn.execute("SELECT chunk_id, embedding::text FROM chunk_vectors")
    }

    hits = search(conn, query, dt.date(2010, 1, 1), limit=5, exact=True)

    nearest = sorted(vectors, key=lambda c: -_cosine(_parse(query), vectors[c]))[:5]
    assert [h.chunk_id for h in hits] == nearest


def test_no_index_and_no_vectors_returns_nothing(conn, home):
    _insert_vectors(conn, 3)
    conn.execute("DELETE FROM chunk_vectors")

    assert search(conn, "[" + ",".join(["0"] * 1024) + "]", dt.date(2010, 1, 1)) == []


def _parse(text: str) -> list[float]:
    return [float(x) for x in text.strip("[]").split(",")]


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    return dot / (math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b)))
