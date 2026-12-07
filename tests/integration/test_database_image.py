"""The test image carries what search needs: pgvector halfvec + HNSW, and pg_search BM25."""

import pytest

pytestmark = pytest.mark.integration


def test_halfvec_hnsw_with_iterative_scan_returns_filtered_rows(conn):
    conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
    conn.execute("CREATE TABLE v (id int, decision_date date, e halfvec(1024))")
    conn.execute(
        "INSERT INTO v SELECT i, date '2000-01-01' + i,"
        " (SELECT array_agg(((i * 31 + d) % 17)::float4 / 17)::halfvec(1024) FROM generate_series(1, 1024) d)"
        " FROM generate_series(1, 300) i"
    )
    conn.execute("CREATE INDEX ON v USING hnsw (e halfvec_cosine_ops) WITH (m = 16, ef_construction = 64)")
    conn.execute("SET hnsw.iterative_scan = relaxed_order")
    conn.execute("SET hnsw.ef_search = 100")

    rows = conn.execute(
        "SELECT id FROM v WHERE decision_date < date '2000-01-01' + 60"
        " ORDER BY e <=> (SELECT e FROM v WHERE id = 1) LIMIT 50"
    ).fetchall()

    assert len(rows) == 50
    assert all(i < 60 for (i,) in rows)


def test_pg_search_bm25_query_respects_a_date_filter(conn):
    conn.execute("CREATE EXTENSION IF NOT EXISTS pg_search CASCADE")
    conn.execute("CREATE TABLE c (id int PRIMARY KEY, decision_date date, text text)")
    conn.execute(
        "INSERT INTO c VALUES"
        " (1, '2001-01-01', 'anticipatory bail under section 438'),"
        " (2, '2010-01-01', 'anticipatory bail and the Gurbaksh Singh principle'),"
        " (3, '2020-01-01', 'anticipatory bail revisited'),"
        " (4, '2020-01-01', 'unrelated tenancy dispute')"
    )
    conn.execute("CREATE INDEX c_bm25 ON c USING bm25 (id, text) WITH (key_field = 'id')")

    rows = conn.execute(
        "SELECT id FROM c WHERE text ||| 'anticipatory bail' AND decision_date < '2015-01-01'"
        " ORDER BY pdb.score(id) DESC"
    ).fetchall()

    assert sorted(i for (i,) in rows) == [1, 2]
