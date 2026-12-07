import pytest
from fake_bucket import FakeBucket
from test_extract_text import PATHS, YEAR, _stage
from test_ingest_corpus import fake_bucket

from indian_sc_judgments_mcp.corpus.download import Pacer
from legal_agent.disk import DiskGuard, LowDisk
from legal_agent.extract import extract_text
from legal_agent.ingest import ingest_corpus
from legal_agent.pipeline import write_report

pytestmark = pytest.mark.integration


def _low(tmp_path):
    return DiskGuard(tmp_path, 100, free=lambda _: 1)


def test_ingest_stops_before_the_first_tar_when_disk_is_low(conn, tmp_path):
    bucket: FakeBucket = fake_bucket()
    with pytest.raises(LowDisk):
        ingest_corpus(
            conn, client=bucket.client(), data_home=tmp_path, tar_years=[2021], pacer=Pacer(0),
            guard=_low(tmp_path),
        )  # fmt: skip
    assert not list((tmp_path / "raw").rglob("english.tar"))


def test_extract_text_stops_after_the_current_tar_and_keeps_its_work(conn, tmp_path):
    home, _ = _stage(conn, tmp_path, [YEAR - 1, YEAR])
    free = iter([10**12, 1])  # enough for the first tar, then low
    guard = DiskGuard(home, 100, free=lambda _: next(free))

    with pytest.raises(LowDisk):
        extract_text(conn, data_home=home, years=[YEAR - 1, YEAR], guard=guard)

    (done,) = conn.execute("SELECT count(*) FROM judgments WHERE raw_snapshot_id IS NOT NULL").fetchone()
    assert done == len(PATHS) - 1  # the first year's tar was saved; the second was not started


def test_the_run_report_lists_disk_use_by_item(conn, tmp_path):
    home, _ = _stage(conn, tmp_path, [YEAR])
    extract_text(conn, data_home=home, years=[YEAR])

    report = write_report(conn, tmp_path / "reports", data_home=home).read_text()

    assert "## Disk use" in report
    for item in ("| tars |", "| raw text |", "| cleaned text |"):
        assert item in report
