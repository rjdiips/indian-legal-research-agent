"""The fixed parsing sample is stratified, stable, and built from Judgments with Masked cases."""

import datetime as dt

import pytest
from test_cite import _corpus

from legal_agent.db.migrate import MIGRATIONS_DIR, migrate
from legal_agent.parsing.docling_reparse import (
    read_sample,
    read_vlm_sample,
    select_sample,
    select_vlm_sample,
    write_sample,
    write_vlm_sample,
)

pytestmark = pytest.mark.integration

TEXT = "A v. B\nThe Judgment of the Court was delivered by X, J.\n1. A paragraph.\n"


def _masked(conn, path, quality, date, index):
    snapshot = conn.execute("SELECT snapshot_id FROM snapshots LIMIT 1").fetchone()[0]
    conn.execute(
        "INSERT INTO masked_cases (case_id, citing_path, opinion, paragraph, as_of_date, query,"
        " gold, text_quality, snapshot_id, masker_version)"
        " VALUES (%s, %s, 1, 1, %s, 'query', %s, %s, %s, '1')",
        [f"case-{index}", path, date, [path], quality, snapshot],
    )


@pytest.fixture
def home(conn, tmp_path):
    paths = {f"2099_1_{i}_20": dict(decision_date=dt.date(1950 + 10 * (i % 8), 1, 1)) for i in range(1, 9)}
    home = _corpus(conn, tmp_path, {path: TEXT for path in paths}, {}, own=paths)
    migrate(conn, MIGRATIONS_DIR)
    conn.execute("DELETE FROM masked_cases")
    for i, path in enumerate(sorted(paths)):
        _masked(
            conn,
            path,
            "ocr" if i % 2 else "born_digital",
            dt.date(1990 + 10 * ((i + 1) % 4), 1, 1),
            i,
        )
    return home


def test_the_sample_is_stable_and_capped(conn, home):
    first = select_sample(conn, size=5)
    again = select_sample(conn, size=5)

    assert first == again and len(first) == 5


def test_the_sample_covers_more_than_one_stratum(conn, home):
    sample = select_sample(conn, size=8)

    qualities = {
        conn.execute("SELECT text_quality FROM masked_cases WHERE citing_path = %s", [p]).fetchone()[0]
        for p in sample
    }
    assert qualities == {"ocr", "born_digital"}


def test_the_sample_meets_the_ocr_minimum(conn, home):
    sample = select_sample(conn, size=6, min_ocr=4)

    qualities = [
        conn.execute("SELECT text_quality FROM masked_cases WHERE citing_path = %s", [p]).fetchone()[0]
        for p in sample
    ]
    assert qualities.count("ocr") == 4 and qualities.count("born_digital") == 2


def test_the_committed_list_reads_back(tmp_path):
    path = write_sample(["2099_1_1_20", "2099_1_2_20"], tmp_path / "sample.json")

    assert read_sample(path) == ["2099_1_1_20", "2099_1_2_20"]


def test_the_vlm_subset_is_ocr_only_stable_and_has_a_fixed_size(conn, home):
    sample = select_sample(conn, size=8)

    first = select_vlm_sample(conn, sample, size=3)
    again = select_vlm_sample(conn, sample, size=3)

    assert first == again and len(first) == 3 and len(set(first)) == 3
    assert {
        conn.execute("SELECT text_quality FROM masked_cases WHERE citing_path = %s", [p]).fetchone()[0]
        for p in first
    } == {"ocr"}


def test_the_vlm_subset_reads_back(tmp_path):
    path = write_vlm_sample(["2099_1_1_20"], tmp_path / "vlm.json")

    assert read_vlm_sample(path) == ["2099_1_1_20"]
