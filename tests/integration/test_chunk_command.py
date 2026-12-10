"""`chunk` on a fixture corpus in Postgres (ticket 07): chunks, offsets, BM25 and vectors on rerun."""

import datetime as dt

import pytest
from test_cite import CITING, _corpus

from indian_sc_judgments_mcp.search.chunk import CHUNKER_VERSION
from indian_sc_judgments_mcp.search.index import build_chunks
from legal_agent.db.migrate import MIGRATIONS_DIR, migrate

pytestmark = pytest.mark.integration

OTHER = "2099_1_60_70"
FILL = (
    "The learned counsel submitted that the principle is settled and that the High Court was wrong "
    "to depart from it when it refused relief on the facts of this particular matter before us today. "
)
A_TEXT = (
    "A v. B\nThe Judgment of the Court was delivered by X, J.\n"
    f"1. {FILL} The word zyzzyva appears only here.\n"
    f"2. {FILL} Nothing rare is in this paragraph.\n"
)
B_TEXT = (
    "C v. D\nThe Judgment of the Court was delivered by Y, J.\n"
    f"1. {FILL} The word zyzzyva also appears here, in a later Judgment.\n"
)


@pytest.fixture
def home(conn, tmp_path):
    home = _corpus(
        conn, tmp_path, {CITING: A_TEXT, OTHER: B_TEXT}, {},
        own={CITING: dict(decision_date=dt.date(2000, 1, 1)),
             OTHER: dict(decision_date=dt.date(2010, 1, 1))},
    )  # fmt: skip
    migrate(conn, MIGRATIONS_DIR)
    return home


def _chunks(conn, path=CITING):
    return conn.execute(
        "SELECT c.ordinal, c.opinion, c.paragraph, c.section, c.char_start, c.char_end, c.text,"
        " c.decision_date, c.section_keys, v.embedding, c.chunker_version, c.snapshot_id"
        " FROM chunks c LEFT JOIN chunk_vectors v ON v.chunk_id = c.chunk_id"
        " WHERE c.path = %s ORDER BY c.ordinal",
        [path],
    ).fetchall()


def test_one_chunk_for_each_numbered_paragraph_and_one_for_the_headnote(conn, home):
    report = build_chunks(conn, data_home=home)

    rows = _chunks(conn)
    assert report.judgments == 2
    assert [r[3] for r in rows] == ["headnote", "body", "body"]
    assert [r[2] for r in rows] == [None, 1, 2]
    assert rows[1][6].startswith("1. ") and "zyzzyva" in rows[1][6]
    assert rows[2][6].startswith("2. ") and "zyzzyva" not in rows[2][6]
    assert all(r[10] == CHUNKER_VERSION and r[11] for r in rows)


def test_offsets_give_back_the_chunk_text(conn, home):
    build_chunks(conn, data_home=home)

    from indian_sc_judgments_mcp.corpus.structure import clean_text_path

    cleaned = clean_text_path(home, CITING).read_text(encoding="utf-8")
    assert all(
        cleaned[s:e] == t
        for s, e, t in conn.execute("SELECT char_start, char_end, text FROM chunks WHERE path = %s", [CITING])
    )


def test_bm25_finds_a_chunk_by_a_rare_word_under_the_date_filter(conn, home):
    build_chunks(conn, data_home=home)

    rows = conn.execute(
        "SELECT path FROM chunks WHERE text ||| 'zyzzyva' AND decision_date < '2005-01-01' ORDER BY path"
    ).fetchall()

    assert rows == [(CITING,)]


def test_a_rerun_keeps_a_vector_whose_text_and_version_did_not_change(conn, home):
    build_chunks(conn, data_home=home)
    (chunk_id,) = conn.execute(
        "SELECT chunk_id FROM chunks WHERE path = %s AND paragraph = 1", [CITING]
    ).fetchone()
    vector = "[" + ",".join(["0.5"] * 1024) + "]"
    conn.execute(
        "INSERT INTO chunk_vectors (chunk_id, embedding, embed_model, chunker_version)"
        " VALUES (%s, %s::halfvec, 'fake', %s)",
        [chunk_id, vector, CHUNKER_VERSION],
    )

    build_chunks(conn, data_home=home)

    (embedding, model) = conn.execute(
        "SELECT embedding, embed_model FROM chunk_vectors WHERE chunk_id = %s", [chunk_id]
    ).fetchone()
    assert embedding is not None and model == "fake"


def test_a_rerun_keeps_the_same_rows(conn, home):
    build_chunks(conn, data_home=home)
    first = _chunks(conn)

    build_chunks(conn, data_home=home)

    assert _chunks(conn) == first
