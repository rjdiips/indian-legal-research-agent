"""Free-space guard for long commands, and the app's disk use by item (spec stories 3-4)."""

from __future__ import annotations

import shutil
from collections.abc import Callable
from pathlib import Path

import psycopg

GB = 1024**3
_LARGE_TABLE = 50 * 1024**2  # tables and indexes under 50 MB are left out of the disk-use list


class LowDisk(RuntimeError):
    """Free disk fell below the limit; the command stopped at a clean boundary."""


class DiskGuard:
    """Call it between units of work (a tar, a batch). It raises `LowDisk` below the limit."""

    def __init__(
        self,
        path: Path,
        min_free_gb: float,
        free: Callable[[Path], int] = lambda p: shutil.disk_usage(p).free,
    ) -> None:
        self.path, self.min_free_bytes, self._free = Path(path), int(min_free_gb * GB), free

    def __call__(self) -> None:
        probe = self.path
        while not probe.exists() and probe != probe.parent:
            probe = probe.parent
        free = self._free(probe)
        if free < self.min_free_bytes:
            raise LowDisk(
                f"stopping: {free / GB:.1f} GB free on the disk of {self.path}, "
                f"below the limit of {self.min_free_bytes / GB:.0f} GB (MIN_FREE_GB). "
                "Free some space and rerun; finished work is kept."
            )


def tree_bytes(path: Path) -> int:
    path = Path(path)
    if not path.exists():
        return 0
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())


def disk_use(conn: psycopg.Connection, data_home: Path, min_bytes: int = _LARGE_TABLE) -> dict[str, int]:
    """Bytes by item: tars, raw text, cleaned text, and each large Postgres table (with its TOAST)
    and index. The one function the run report and the retrieval report share."""
    home = Path(data_home)
    tars = sum(f.stat().st_size for f in (home / "raw").rglob("*.tar") if f.is_file())
    use = {
        "tars": tars,
        "raw text": tree_bytes(home / "text" / "raw"),
        "cleaned text": tree_bytes(home / "text" / "clean"),
    }
    rows = conn.execute(
        "SELECT c.relname, CASE c.relkind WHEN 'i' THEN 'index' ELSE 'table' END AS kind,"
        " CASE c.relkind WHEN 'i' THEN pg_relation_size(c.oid) ELSE pg_table_size(c.oid) END AS size"
        " FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
        " WHERE n.nspname = 'public' AND c.relkind IN ('r', 'i')"
        " AND (CASE c.relkind WHEN 'i' THEN pg_relation_size(c.oid) ELSE pg_table_size(c.oid) END) >= %s"
        " ORDER BY size DESC, kind, c.relname",
        [min_bytes],
    ).fetchall()
    for name, kind, size in rows:
        use[f"postgres {kind} {name}"] = size
    return use


def disk_use_lines(use: dict[str, int]) -> list[str]:
    return [
        "| Item | Size |",
        "|---|---|",
        *(f"| {item} | {_size(n)} |" for item, n in use.items()),
    ]


def _size(n: int) -> str:
    return f"{n / GB:.2f} GB" if n >= GB else f"{n / 1024**2:.1f} MB"
