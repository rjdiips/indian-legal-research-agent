"""The BM25 channel on a fixture corpus in Postgres (ticket 09)."""

import datetime as dt

import pytest
from test_cite import CITING, _corpus

from indian_sc_judgments_mcp.search.bm25 import query_terms, search
from indian_sc_judgments_mcp.search.index import build_chunks
from legal_agent.db.migrate import MIGRATIONS_DIR, migrate

pytestmark = pytest.mark.integration

OTHER = "2099_1_60_70"
FILL = (
    "The learned counsel submitted that the principle is settled and that the High Court was wrong "
    "to depart from it when it refused relief on the facts of this particular matter before us today. "
)
A_TEXT = f"A v. B\nThe Judgment of the Court was delivered by X, J.\n1. {FILL} The word zyzzyva is here.\n"
B_TEXT = f"C v. D\nThe Judgment of the Court was delivered by Y, J.\n1. {FILL} The word zyzzyva is later.\n"


@pytest.fixture
def home(conn, tmp_path):
    home = _corpus(
        conn, tmp_path, {CITING: A_TEXT, OTHER: B_TEXT}, {},
        own={CITING: dict(decision_date=dt.date(2000, 1, 1)),
             OTHER: dict(decision_date=dt.date(2010, 1, 1))},
    )  # fmt: skip
    migrate(conn, MIGRATIONS_DIR)
    build_chunks(conn, data_home=home)
    return home


def test_the_query_uses_every_term_after_stop_words():
    terms = query_terms("The anticipatory bail under section 438 of the Code")

    assert terms == ["anticipatory", "bail", "under", "section", "438", "code"]


def test_the_citation_marker_is_not_a_term():
    assert query_terms("[CITATION] anticipatory bail [CITATION]") == ["anticipatory", "bail"]


def test_the_idf_setting_keeps_the_rarest_terms():
    terms = query_terms(
        "common rare rarest",
        max_terms=2,
        document_frequency={"common": 100, "rare": 5, "rarest": 1},
        total_documents=100,
    )

    assert terms == ["rarest", "rare"]


def test_bm25_finds_a_chunk_by_a_rare_word_under_the_date_filter(conn, home):
    hits = search(conn, "zyzzyva", dt.date(2005, 1, 1))

    assert [h.path for h in hits] == [CITING]
    assert hits[0].paragraph == 1 and "zyzzyva" in hits[0].text


def test_bm25_returns_only_earlier_judgments(conn, home):
    hits = search(conn, "zyzzyva", dt.date(2015, 1, 1))

    assert sorted(h.path for h in hits) == sorted([CITING, OTHER])


def test_bm25_with_no_usable_terms_returns_nothing(conn, home):
    assert search(conn, "the of and", dt.date(2015, 1, 1)) == []


def test_search_judgments_bm25_only_runs_without_a_model(conn, home, postgres_url):
    import asyncio

    from indian_sc_judgments_mcp.search.service import search_judgments

    result = asyncio.run(
        search_judgments("zyzzyva", dt.date(2005, 1, 1), mode="bm25", dsn=postgres_url)
    )

    assert [j.path for j in result.judgments] == [CITING]
    assert {"bm25", "channels", "fusion"} <= set(result.timings)


def test_search_judgments_hybrid_runs_all_three_channels(conn, home, postgres_url):
    import asyncio

    from indian_sc_judgments_mcp.search.service import search_judgments

    result = asyncio.run(
        search_judgments(
            "zyzzyva",
            dt.date(2005, 1, 1),
            dsn=postgres_url,
            embed=lambda _query: [0.0] * 1024,
        )
    )

    assert CITING in {j.path for j in result.judgments}
    assert {"bm25", "dense", "exact", "channels", "fusion"} <= set(result.timings)


def test_the_idf_setting_keeps_the_rarest_term_at_the_seam(conn, home):
    ids = [row[0] for row in conn.execute("SELECT chunk_id FROM chunks ORDER BY chunk_id")]
    for chunk_id, text in zip(
        ids, ["commonword commonword", "commonword commonword", "commonword rareword"], strict=False
    ):
        conn.execute("UPDATE chunks SET text = %s WHERE chunk_id = %s", [text, chunk_id])

    hits = search(conn, "commonword rareword", dt.date(2015, 1, 1), max_terms=1)

    assert [h.text for h in hits] == ["commonword rareword"]


def test_search_judgments_returns_fifty_judgments_when_fifty_match(conn, tmp_path, postgres_url):
    import asyncio

    from indian_sc_judgments_mcp.search.index import build_chunks
    from indian_sc_judgments_mcp.search.service import search_judgments

    texts = {
        f"2099_1_{i + 1}_20": (
            "A v. B\nThe Judgment of the Court was delivered by X, J.\n"
            "1. The rare word zyzzyva is in this paragraph.\n"
            "2. The rare word zyzzyva is also in this paragraph.\n"
        )
        for i in range(60)
    }
    home = _corpus(
        conn, tmp_path, texts, {}, own={path: dict(decision_date=dt.date(1990, 1, 1)) for path in texts}
    )
    build_chunks(conn, data_home=home)

    result = asyncio.run(
        search_judgments("zyzzyva", dt.date(2005, 1, 1), mode="bm25", dsn=postgres_url, limit=50)
    )

    assert len(result.judgments) == 50
    assert len({j.path for j in result.judgments}) == 50
