"""Graph expansion on a fixture corpus in Postgres (ticket 14). A later Judgment is never added."""

import datetime as dt

import pytest
from test_cite import CITING, _corpus

from indian_sc_judgments_mcp.search.expand import expand
from indian_sc_judgments_mcp.search.index import build_chunks
from indian_sc_judgments_mcp.search.service import JudgmentHit
from legal_agent.db.migrate import MIGRATIONS_DIR, migrate

pytestmark = pytest.mark.integration

B = "1990_1_10_20"
C = "2010_1_10_20"
D = "1995_1_10_20"
TEXT = "A v. B\nThe Judgment of the Court was delivered by X, J.\n1. A paragraph of text.\n"


@pytest.fixture
def home(conn, tmp_path):
    home = _corpus(
        conn, tmp_path, {CITING: TEXT, B: TEXT, D: TEXT}, {C: dict(decision_date=dt.date(2010, 1, 1))},
        own={
            CITING: dict(decision_date=dt.date(2000, 1, 1)),
            B: dict(decision_date=dt.date(1990, 1, 1)),
            D: dict(decision_date=dt.date(1995, 1, 1)),
        },
    )  # fmt: skip
    migrate(conn, MIGRATIONS_DIR)
    build_chunks(conn, data_home=home)
    _link(conn, CITING, C)
    _link(conn, CITING, D)
    _link(conn, B, D)
    return home


def _link(conn, citing: str, cited: str) -> None:
    conn.execute(
        "INSERT INTO citations (citing_path, cited_path, raw, category, method, opinion,"
        " char_start, char_end, snapshot_id, extractor_version)"
        " VALUES (%s, %s, 'x', 'supreme_court', 'string', 1, 0, 1,"
        " (SELECT snapshot_id FROM snapshots LIMIT 1), 'test')",
        [citing, cited],
    )


def test_expansion_adds_an_earlier_neighbour_and_never_a_later_one(conn, home):
    pool = [JudgmentHit(CITING, 1.0, ()), JudgmentHit(B, 0.5, ())]

    expanded = expand(conn, pool, dt.date(2005, 1, 1))

    assert {j.path for j in expanded} == {CITING, B, D}
    assert C not in {j.path for j in expanded}


def test_an_added_judgment_keeps_its_chunks(conn, home):
    expanded = expand(conn, [JudgmentHit(CITING, 1.0, ())], dt.date(2005, 1, 1))

    added = next(j for j in expanded if j.path == D)
    assert added.chunks and all(c.path == D for c in added.chunks)


def test_a_neighbour_already_in_the_pool_is_not_added_twice(conn, home):
    expanded = expand(conn, [JudgmentHit(CITING, 1.0, ()), JudgmentHit(D, 0.5, ())], dt.date(2005, 1, 1))

    assert [j.path for j in expanded].count(D) == 1


def test_a_repeated_link_counts_one_top_judgment(conn, home):
    _link(conn, CITING, D)  # A already links to D once; a verbose Judgment links twice

    expanded = expand(conn, [JudgmentHit(CITING, 1.0, ()), JudgmentHit(B, 0.5, ())], dt.date(2005, 1, 1))

    added = next(j for j in expanded if j.path == D)
    assert added.score == 2  # A and B, not three mention rows
