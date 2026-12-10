"""`embed` on a fixture corpus in Postgres (ticket 10). A fake model stands in for bge-m3."""

import datetime as dt

import pytest
from test_cite import CITING, _corpus

from indian_sc_judgments_mcp.search.embedding import check_parity, embed_chunks, pending_texts
from indian_sc_judgments_mcp.search.index import build_chunks
from legal_agent.db.migrate import MIGRATIONS_DIR, migrate
from legal_agent.disk import LowDisk

pytestmark = pytest.mark.integration

OTHER = "2099_1_60_70"
A_TEXT = "A v. B\nThe Judgment of the Court was delivered by X, J.\n1. The earlier paragraph.\n"
B_TEXT = "C v. D\nThe Judgment of the Court was delivered by Y, J.\n1. The later paragraph.\n"


class FakeModel:
    def __init__(self, *, fail_above: int | None = None, always_oom: bool = False, shift: int = 0):
        self.fail_above, self.always_oom, self.shift = fail_above, always_oom, shift
        self.texts: list[str] = []

    def encode(self, texts: list[str]) -> list[list[float]]:
        from indian_sc_judgments_mcp.search.models import ModelOutOfMemory

        if self.always_oom or (self.fail_above is not None and len(texts) > self.fail_above):
            raise ModelOutOfMemory("out of memory")
        self.texts += list(texts)
        return [[(i + self.shift) % 7 / 7 for i in range(1024)] for _ in texts]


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


def _run(conn, home, model=None, **kwargs):
    model = model or FakeModel()
    report = embed_chunks(
        conn,
        data_home=home,
        make_model=lambda _device: model,
        device="cpu",
        model_name="fake",
        **kwargs,
    )
    return report, model


def _vectors(conn):
    return conn.execute("SELECT embedding IS NOT NULL, embed_model FROM chunk_vectors").fetchall()


def test_embed_stores_a_vector_and_the_model_name(conn, home):
    report, _ = _run(conn, home)

    assert report.embedded == len(_vectors(conn))
    assert {(present, model) for present, model in _vectors(conn)} == {(True, "fake")}


def test_a_rerun_skips_chunks_that_have_a_vector(conn, home):
    _run(conn, home)

    report, model = _run(conn, home)

    assert report.embedded == 0 and model.texts == []


def test_a_batch_is_committed_before_the_guard_stops_it(conn, home):
    calls = 0

    def guard():
        nonlocal calls
        calls += 1
        if calls > 1:
            raise LowDisk("stopping")

    with pytest.raises(LowDisk):
        _run(conn, home, batch_size=1, guard=guard)

    assert any(present for present, _ in _vectors(conn))


def test_oom_halves_the_batch(conn, home):
    report, model = _run(conn, home, FakeModel(fail_above=2), batch_size=4)

    assert report.embedded == len(_vectors(conn))
    assert report.device == "cpu"


def test_oom_at_one_moves_to_cpu(conn, home):
    gpu, cpu = FakeModel(always_oom=True), FakeModel()

    report = embed_chunks(
        conn,
        data_home=home,
        make_model=lambda device: gpu if device == "cuda" else cpu,
        device="cuda",
        model_name="fake",
    )

    assert report.device == "cpu"
    assert all(present for present, _ in _vectors(conn))


def test_newest_judgments_are_embedded_first(conn, home):
    _, model = _run(conn, home, batch_size=1)

    # The later Judgment's headnote is its first chunk; its body follows. The earlier one comes last.
    assert "later paragraph" in " ".join(model.texts[:2])
    assert model.texts[-1].endswith("earlier paragraph.")


def test_since_embeds_only_judgments_on_or_after_the_date(conn, home):
    report, model = _run(conn, home, since=dt.date(2005, 1, 1))

    assert report.embedded == len(model.texts)
    present = conn.execute(
        "SELECT c.path, bool_and(v.chunk_id IS NOT NULL) FROM chunks c"
        " LEFT JOIN chunk_vectors v ON v.chunk_id = c.chunk_id GROUP BY c.path"
    ).fetchall()
    assert dict(present) == {CITING: False, OTHER: True}


def test_small_pages_walk_the_same_order_and_embed_every_chunk_once(conn, home):
    expected = pending_texts(conn, limit=100, model_name="fake")

    report, model = _run(conn, home, batch_size=1, page_size=1)

    assert model.texts == expected
    assert report.embedded == len(expected) == len(set(expected))


def test_a_stop_and_restart_never_embeds_a_chunk_twice(conn, home):
    calls = 0

    def guard():
        nonlocal calls
        calls += 1
        if calls > 1:
            raise LowDisk("stopping")

    stopped = FakeModel()
    with pytest.raises(LowDisk):
        _run(conn, home, model=stopped, batch_size=1, page_size=2, guard=guard)
    assert stopped.texts  # the first batch was committed

    report, rest = _run(conn, home, batch_size=1, page_size=2)

    assert not set(stopped.texts) & set(rest.texts)
    assert report.embedded + len(stopped.texts) == len(_vectors(conn))


def test_the_hnsw_index_is_built_at_the_end(conn, home):
    _run(conn, home)

    (name,) = conn.execute(
        "SELECT indexname FROM pg_indexes WHERE indexname = 'chunk_vectors_hnsw_idx'"
    ).fetchone()
    assert name == "chunk_vectors_hnsw_idx"


def test_pending_texts_are_for_the_model_and_chunker_version(conn, home):
    texts = pending_texts(conn, limit=100, model_name="fake")

    assert texts and all(isinstance(t, str) for t in texts)


def test_parity_accepts_close_vectors_and_rejects_far_ones():
    class Close:
        def encode(self, texts):
            return [[1.0] + [0.0] * 1023 for _ in texts]

    class Far:
        def encode(self, texts):
            return [[0.0, 1.0] + [0.0] * 1022 for _ in texts]

    check_parity(lambda device: Close(), ["one"])  # no raise
    with pytest.raises(RuntimeError):
        check_parity(lambda device: Close() if device == "cuda" else Far(), ["one"])


def test_a_chunker_version_bump_reembeds_once(conn, home, monkeypatch):
    from indian_sc_judgments_mcp.search import embedding, index

    _run(conn, home)
    monkeypatch.setattr(index, "CHUNKER_VERSION", "3")
    monkeypatch.setattr(embedding, "CHUNKER_VERSION", "3")

    build_chunks(conn, data_home=home)
    assert {version for (version,) in conn.execute("SELECT chunker_version FROM chunks")} == {"3"}
    (vectors,) = conn.execute("SELECT count(*) FROM chunk_vectors").fetchone()
    assert vectors == 0

    first, _ = _run(conn, home)
    second, model = _run(conn, home)
    assert first.embedded == len(_vectors(conn))
    assert second.embedded == 0 and model.texts == []
