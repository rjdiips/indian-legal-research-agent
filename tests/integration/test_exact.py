"""The exact-match channel on a fixture corpus in Postgres (ticket 12)."""

import datetime as dt

import pytest
from test_cite import CITING, _corpus

from indian_sc_judgments_mcp.search.exact import search
from indian_sc_judgments_mcp.search.index import build_chunks
from legal_agent.db.migrate import MIGRATIONS_DIR, migrate

pytestmark = pytest.mark.integration

CITED = "2013_6_453_474"
CITING_TEXT = (
    "A v. B\nThe Judgment of the Court was delivered by X, J.\n"
    "1. The rule in [2013] 6 SCR 453 applies to this case.\n"
)
CITED_TEXT = (
    "Ramesh v. State\nThe Judgment of the Court was delivered by Y, J.\n"
    "1. Section 438 CrPC gives anticipatory bail on these facts.\n"
)


@pytest.fixture
def home(conn, tmp_path):
    home = _corpus(
        conn, tmp_path, {CITING: CITING_TEXT, CITED: CITED_TEXT}, {},
        own={
            CITING: dict(decision_date=dt.date(2000, 1, 1)),
            CITED: dict(
                citation="[2013] 6 S.C.R. 453",
                decision_date=dt.date(1990, 1, 1),
                petitioner="RAMESH KUMAR",
                respondent="STATE OF PUNJAB",
            ),
        },
    )  # fmt: skip
    migrate(conn, MIGRATIONS_DIR)
    build_chunks(conn, data_home=home)
    return home


def test_a_resolvable_citation_string_returns_that_judgment_first(conn, home):
    hits = search(conn, "The rule in [2013] 6 SCR 453 applies here", dt.date(2000, 1, 1))

    assert hits and hits[0].path == CITED


def test_a_citation_of_a_later_judgment_is_not_returned(conn, home):
    assert search(conn, "The rule in [2013] 6 SCR 453 applies here", dt.date(1980, 1, 1)) == []


def test_a_statute_mention_returns_chunks_with_that_key(conn, home):
    hits = search(conn, "Sec. 438 Cr.P.C.", dt.date(2000, 1, 1))

    assert hits and {h.path for h in hits} == {CITED}


def test_a_statute_key_respects_the_date_filter(conn, home):
    assert search(conn, "Sec. 438 Cr.P.C.", dt.date(1980, 1, 1)) == []


def test_a_query_with_neither_gives_no_results_not_an_error(conn, home):
    assert search(conn, "a tenancy dispute about rent", dt.date(2000, 1, 1)) == []
