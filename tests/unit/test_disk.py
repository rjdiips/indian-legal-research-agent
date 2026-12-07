import pytest

from legal_agent.disk import GB, DiskGuard, LowDisk, disk_use_lines


def test_the_guard_passes_with_enough_free_space(tmp_path):
    DiskGuard(tmp_path, 100, free=lambda _: 150 * GB)()


def test_the_guard_stops_below_the_limit_with_a_clear_message(tmp_path):
    with pytest.raises(LowDisk, match=r"99\.0 GB free.*limit of 100 GB"):
        DiskGuard(tmp_path / "not" / "made" / "yet", 100, free=lambda _: 99 * GB)()


def test_disk_use_lines_make_a_table():
    lines = disk_use_lines({"tars": 3 * GB, "raw text": 5 * 1024**2})
    assert lines[2:] == ["| tars | 3.00 GB |", "| raw text | 5.0 MB |"]
