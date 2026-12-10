"""`retrieval-eval` end to end on a fixture corpus in Postgres (ticket 15), with fake models."""

import datetime as dt
import math

import pytest
from test_cite import _corpus

from indian_sc_judgments_mcp.search.chunk import CHUNKER_VERSION
from indian_sc_judgments_mcp.search.index import build_chunks
from legal_agent.db.migrate import MIGRATIONS_DIR, migrate
from legal_agent.eval.retrieval_eval import retrieval_eval, write_retrieval_report

pytestmark = pytest.mark.integration

CITING = "2099_1_1_10"
EARLY = "2090_1_2_20"
MIDDLE = "2095_1_3_30"
LATE = "2099_1_4_40"
OTHER = "2099_1_5_50"

FILL = (
    "The learned counsel submitted that the principle is settled and that the High Court was wrong "
    "to depart from it when it refused relief on the facts of this particular matter before us today. "
)
TEXTS = {
    CITING: f"A v. B\nThe Judgment of the Court was delivered by X, J.\n1. {FILL}\n",
    EARLY: f"C v. D\nThe Judgment of the Court was delivered by Y, J.\n1. {FILL} The word zyzzyva is here.\n",
    MIDDLE: f"E v. F\nThe Judgment of the Court was delivered by Z, J.\n1. {FILL} The word quokka is here.\n",
    LATE: f"G v. H\nThe Judgment of the Court was delivered by W, J.\n1. {FILL} The word axolotl is here.\n",
    OTHER: f"I v. J\nThe Judgment of the Court was delivered by V, J.\n1. {FILL} The word narwhal is here.\n",
}
OWN = {
    CITING: dict(decision_date=dt.date(2010, 1, 1)),
    EARLY: dict(decision_date=dt.date(1990, 1, 1), title="C versus D", petitioner="Zyzzyva Corp"),
    MIDDLE: dict(decision_date=dt.date(1995, 1, 1), title="E versus F"),
    LATE: dict(decision_date=dt.date(1999, 1, 1), title="G versus H"),
    OTHER: dict(decision_date=dt.date(1998, 1, 1), title="I versus J"),
}


class FakeEmbed:
    def __init__(self, vector):
        self.vector = vector
        self.calls = 0

    def __call__(self, _query):
        self.calls += 1
        return self.vector


class FakeReranker:
    def score(self, _query, texts):
        return [2.0 if "zyzzyva" in text else 0.0 for text in texts]


@pytest.fixture
def home(conn, tmp_path):
    home = _corpus(conn, tmp_path, TEXTS, {}, own=OWN)
    migrate(conn, MIGRATIONS_DIR)
    build_chunks(conn, data_home=home)
    conn.execute(
        "INSERT INTO chunk_vectors (chunk_id, embedding, embed_model, chunker_version)"
        " SELECT c.chunk_id, (SELECT array_agg(((c.ordinal * 31 + d) %% 17)::float4 / 17)"
        "::halfvec(1024) FROM generate_series(1, 1024) d), 'fake', %s"
        " FROM chunks c WHERE c.path <> %s",
        [CHUNKER_VERSION, OTHER],
    )
    cases = [
        ("case-1", EARLY, "zyzzyva", [EARLY, MIDDLE]),
        ("case-2", MIDDLE, "quokka", [MIDDLE]),
        ("case-3", LATE, "axolotl", [LATE]),
        # a Gold Judgment without vectors: the whole case is left out of the comparison
        ("case-4", OTHER, "narwhal", [OTHER]),
    ]
    snapshot = conn.execute("SELECT snapshot_id FROM snapshots LIMIT 1").fetchone()[0]
    for index, (case_id, _gold_a, query_word, gold) in enumerate(cases):
        conn.execute(
            "INSERT INTO masked_cases (case_id, citing_path, opinion, paragraph, as_of_date, query,"
            " gold, text_quality, snapshot_id, masker_version)"
            " VALUES (%s, %s, 1, %s, %s, %s, %s, 'born_digital', %s, '1')",
            [
                case_id,
                CITING,
                index + 1,
                dt.date(2010, 1, 1),
                f"{query_word} {FILL}",
                gold,
                snapshot,
            ],
        )
    return home


def _run(conn, home, postgres_url, **kwargs):
    vector = conn.execute(
        "SELECT v.embedding::text FROM chunk_vectors v JOIN chunks c USING (chunk_id)"
        " WHERE c.path = %s LIMIT 1",
        [EARLY],
    ).fetchone()[0]
    embed = FakeEmbed([float(x) for x in vector.strip("[]").split(",")])
    return retrieval_eval(
        conn,
        data_home=home,
        dsn=postgres_url,
        embed=embed,
        reranker=FakeReranker(),
        sample_size=2,
        latency_cases=2,
        warmup=1,
        machine={"device": "cpu", "cpu": "test", "threads": 1, "load": "0.0"},
        model_name="fake",
        **kwargs,
    )


def test_every_configuration_runs_and_the_report_lists_them(conn, home, postgres_url, tmp_path):
    report = _run(conn, home, postgres_url)

    path = write_retrieval_report(conn, report, tmp_path / "reports", data_home=home)
    text = path.read_text()

    assert report.searchable == 4
    assert report.cases_total == 4 and report.cases_used == 3 and report.cases_excluded == 1
    assert set(report.outcomes) == {
        "bm25",
        "dense",
        "hybrid",
        "hybrid+rerank",
        "hybrid+rerank+expand",
    }
    for label in ("BM25", "Dense", "Hybrid", "reranker", "graph expansion"):
        assert label in text
    assert "recall@50" in text and "nDCG@10" in text and "MRR" in text
    assert report.cases_may_leak == 1
    assert "May-leak check" in text
    assert "without the may-leak flag" in text
    assert "Order of the configurations" in text
    assert "1 of 3" in text


def test_the_report_gives_intervals_decades_and_the_sample(conn, home, postgres_url, tmp_path):
    report = _run(conn, home, postgres_url)

    text = write_retrieval_report(conn, report, tmp_path / "reports", data_home=home).read_text()

    assert "95% interval" in text
    assert "1990s" in text and "1990 on" in text
    assert "By decade of the Gold Judgment" in text
    assert "stable-hash sample" in text
    assert "HNSW recall" in text
    assert "statute-section key" in text
    assert "citation-string part" in text
    assert "| tars |" in text or "Disk use" in text


def test_the_report_has_no_timestamps_outside_latency(conn, home, postgres_url, tmp_path):
    report = _run(conn, home, postgres_url)

    text = write_retrieval_report(conn, report, tmp_path / "reports", data_home=home).read_text()

    assert "machine-dependent" in text.lower()
    assert "2026-" not in text and "T12:" not in text


def test_the_metrics_are_finite(conn, home, postgres_url):
    report = _run(conn, home, postgres_url)

    for config in report.outcomes.values():
        for outcome in config.values():
            assert math.isfinite(sum(outcome.timings.values()))


def test_bm25_through_retrieval_eval_sees_only_embedded_judgments(conn, tmp_path, postgres_url):
    # 120 Judgments each match `zyzzyva`; half of the chunks (60 whole Judgments) have a vector.
    paths = [f"2099_1_{i + 1:03d}_20" for i in range(120)]
    texts = {
        path: (
            "A v. B\nThe Judgment of the Court was delivered by X, J.\n"
            "1. The rare word zyzzyva is in this paragraph.\n"
            "2. The rare word zyzzyva is also in this paragraph.\n"
        )
        for path in paths
    }
    home = _corpus(
        conn, tmp_path, texts, {}, own={path: dict(decision_date=dt.date(1990, 1, 1)) for path in paths}
    )
    build_chunks(conn, data_home=home)
    embedded = paths[:60]
    conn.execute(
        "INSERT INTO chunk_vectors (chunk_id, embedding, embed_model, chunker_version)"
        " SELECT chunk_id, (SELECT array_agg(1.0 / sqrt(1024))::halfvec(1024)"
        " FROM generate_series(1, 1024)), 'fake', %s FROM chunks WHERE path = ANY(%s)",
        [CHUNKER_VERSION, embedded],
    )
    snapshot = conn.execute("SELECT snapshot_id FROM snapshots LIMIT 1").fetchone()[0]
    conn.execute(
        "INSERT INTO masked_cases (case_id, citing_path, opinion, paragraph, as_of_date, query,"
        " gold, text_quality, snapshot_id, masker_version)"
        " VALUES ('case-bm25', %s, 1, 1, %s, %s, %s, 'born_digital', %s, '2')",
        [paths[0], dt.date(2010, 1, 1), f"zyzzyva {FILL}", [paths[0]], snapshot],
    )

    report = retrieval_eval(
        conn,
        data_home=home,
        dsn=postgres_url,
        embed=FakeEmbed([1.0 / math.sqrt(1024)] * 1024),
        reranker=None,
        model_name="fake",
        machine={"device": "cpu", "cpu": "test", "threads": 1, "load": "0.0"},
    )

    assert report.searchable == 60
    ranked = report.outcomes["bm25"]["case-bm25"].ranked
    assert len(ranked) == 50  # the channels fill their list with embedded Judgments only
    assert set(ranked) <= set(embedded) and report.checked_removed == 0
