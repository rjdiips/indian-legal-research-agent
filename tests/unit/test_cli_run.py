"""`legal-agent run` must pass its Reporter years to the pipeline, so `run --tar-years 1950-2026`
reproduces the full-corpus Snapshot instead of silently using the default years (ticket 03 review)."""

from types import SimpleNamespace

from legal_agent import cli


class _Connection:
    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False


def test_run_passes_the_tar_years_to_run_corpus(monkeypatch, tmp_path):
    seen = {}

    def fake_run_corpus(conn, *, client, data_home, guard, tar_years):
        seen["tar_years"] = tuple(tar_years)
        return tmp_path / "corpus.md"

    monkeypatch.setattr(
        cli,
        "Settings",
        lambda: SimpleNamespace(database_url="x", sc_judgments_home=tmp_path, min_free_gb=100),
    )
    monkeypatch.setattr(cli.psycopg, "connect", lambda *_a, **_k: _Connection())
    monkeypatch.setattr(cli.httpx, "Client", _Connection)
    monkeypatch.setattr(cli, "run_corpus", fake_run_corpus)

    assert cli.main(["run", "--tar-years", "1950-2026"]) == 0
    assert seen["tar_years"] == tuple(range(1950, 2027))
