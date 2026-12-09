"""The fixed parsing sample and a resumable Docling re-parse (ticket 17).

The sample is 200 Citing Judgments that have Masked cases, stratified by decade and Text quality and
chosen by the stable hash of their path. It is a committed list. Each PDF is read from its Reporter
year's tar and parsed with Docling on CPU, one Judgment at a time. The text lands in
`<data_home>/text/docling/<path>.txt` and its parse time next to it in `<path>.json`, never over the
existing cleaned text. A rerun skips a Judgment already parsed by the same Docling version.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import io
import json
import math
import tarfile
import time
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

import psycopg

from indian_sc_judgments_mcp.corpus.extract import PDF_SUFFIX, write_atomic
from indian_sc_judgments_mcp.corpus.fetch import english_tar_keys, local_path

SAMPLE_SIZE = 200
SAMPLE_PATH = Path(__file__).with_name("parsing_sample.json")


@dataclass(frozen=True)
class ParsedDoc:
    text: str
    pages: int


class Parser(Protocol):
    name: str

    def parse(self, pdf: bytes) -> ParsedDoc: ...


class DoclingParser:
    """Docling on the CPU. The extra is installed only for a real run."""

    def __init__(self) -> None:
        from importlib.metadata import version

        from docling.document_converter import DocumentConverter

        self.name = f"docling-{version('docling')}"
        self.converter = DocumentConverter()

    def parse(self, pdf: bytes) -> ParsedDoc:
        from docling.datamodel.base_models import DocumentStream

        result = self.converter.convert(DocumentStream(name="judgment.pdf", stream=io.BytesIO(pdf)))
        document = result.document
        # Shortcut: markdown keeps headings and table text; use a plain-text export if Docling adds one.
        export = getattr(document, "export_to_text", None)
        text = export() if export else document.export_to_markdown()
        return ParsedDoc(text, pages=len(document.pages))


@dataclass
class ReparseReport:
    parsed: int = 0
    skipped: int = 0
    pages: int = 0
    errors: dict[str, str] = field(default_factory=dict)
    seconds: float = 0.0


def docling_dir(data_home: Path) -> Path:
    return Path(data_home) / "text" / "docling"


def docling_text_path(data_home: Path, path: str) -> Path:
    return docling_dir(data_home) / f"{path}.txt"


def docling_meta_path(data_home: Path, path: str) -> Path:
    return docling_dir(data_home) / f"{path}.json"


def read_parse(data_home: Path, path: str) -> dict | None:
    try:
        return json.loads(docling_meta_path(data_home, path).read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def select_sample(
    conn: psycopg.Connection, *, size: int = SAMPLE_SIZE, snapshot_id: str | None = None
) -> list[str]:
    """A stratified stable-hash sample of Citing Judgments that have Masked cases."""
    snapshot_id = snapshot_id or _latest_snapshot(conn)
    rows = conn.execute(
        "SELECT DISTINCT m.citing_path, j.decision_date, m.text_quality FROM masked_cases m"
        " JOIN judgments j ON j.path = m.citing_path WHERE m.snapshot_id = %s",
        [snapshot_id],
    ).fetchall()
    strata: dict[tuple[str, str], list[str]] = defaultdict(list)
    for path, date, quality in rows:
        strata[(_decade(date), quality or "unknown")].append(path)
    for paths in strata.values():
        paths.sort(key=lambda p: hashlib.md5(p.encode()).hexdigest())
    allocation = _allocate({key: len(paths) for key, paths in strata.items()}, size)
    chosen = [path for key in sorted(strata) for path in strata[key][: allocation[key]]]
    chosen.sort(key=lambda p: hashlib.md5(p.encode()).hexdigest())
    return chosen


def write_sample(paths: Sequence[str], path: Path = SAMPLE_PATH) -> Path:
    path.write_text(json.dumps(sorted(paths), indent=2) + "\n", encoding="utf-8")
    return path


def read_sample(path: Path = SAMPLE_PATH) -> list[str]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as missing:
        raise LookupError(
            f"no parsing sample at {path}; run parsing-eval once to write it, then commit it"
        ) from missing


def ensure_sample(conn: psycopg.Connection, *, path: Path = SAMPLE_PATH) -> list[str]:
    if path.exists():
        return read_sample(path)
    paths = select_sample(conn)
    write_sample(paths, path)
    return paths


def parse_sample(
    judgments: Sequence[tuple[str, int]],
    *,
    data_home: Path,
    parser: Parser,
    guard: Callable[[], None] | None = None,
    progress: Callable[[str, ParsedDoc, float], None] | None = None,
) -> ReparseReport:
    """Parse each (path, Reporter year) from its year's tar, newest work not repeated."""
    report = ReparseReport()
    started = time.perf_counter()
    by_year: dict[int, list[str]] = defaultdict(list)
    for path, year in judgments:
        meta = read_parse(data_home, path)
        done = (
            meta is not None
            and meta.get("docling_version") == parser.name
            and docling_text_path(data_home, path).is_file()
        )
        if done:
            report.skipped += 1
        else:
            by_year[year].append(path)
    for year in sorted(by_year):
        if guard:
            guard()
        tar_path = local_path(data_home, english_tar_keys(year)[1])
        try:
            with tarfile.open(tar_path, mode="r") as tar:
                _parse_year(tar, by_year[year], data_home, parser, report, progress)
        except (FileNotFoundError, tarfile.TarError) as missing:
            for path in by_year[year]:
                report.errors[path] = f"no readable tar at {tar_path}: {missing}"
    report.seconds = time.perf_counter() - started
    return report


def _parse_year(
    tar: tarfile.TarFile,
    paths: Sequence[str],
    data_home: Path,
    parser: Parser,
    report: ReparseReport,
    progress: Callable[[str, ParsedDoc, float], None] | None,
) -> None:
    for path in paths:
        try:
            member = tar.getmember(f"{path}{PDF_SUFFIX}")
        except KeyError:
            report.errors[path] = f"no {path}{PDF_SUFFIX} in {tar.name}"
            continue
        handle = tar.extractfile(member)
        pdf = handle.read() if handle else b""
        clock = time.perf_counter()
        try:
            parsed = parser.parse(pdf)
        except Exception as error:  # one bad PDF must not stop the sample
            report.errors[path] = f"{type(error).__name__}: {error}"
            continue
        seconds = time.perf_counter() - clock
        _save(data_home, path, parsed, parser.name, seconds)
        report.parsed += 1
        report.pages += parsed.pages
        if progress:
            progress(path, parsed, seconds)


def _save(data_home: Path, path: str, parsed: ParsedDoc, version: str, seconds: float) -> None:
    write_atomic(docling_text_path(data_home, path), parsed.text.encode("utf-8"))
    pages = max(1, parsed.pages)
    meta = {
        "path": path,
        "docling_version": version,
        "pages": parsed.pages,
        "seconds": round(seconds, 3),
        "seconds_per_page": round(seconds / pages, 3),
    }
    write_atomic(
        docling_meta_path(data_home, path),
        (json.dumps(meta, sort_keys=True) + "\n").encode("utf-8"),
    )


def _allocate(counts: dict[tuple[str, str], int], size: int) -> dict[tuple[str, str], int]:
    """Proportional allocation with a floor and a cap, deterministic by stratum name."""
    total = sum(counts.values())
    if not total:
        return {}
    wanted = min(size, total)
    quota = {key: wanted * n / total for key, n in counts.items()}
    allocation = {key: min(n, max(1, math.floor(quota[key]))) for key, n in counts.items()}
    while sum(allocation.values()) > wanted:
        key = max(key for key in allocation if allocation[key] > 0)
        allocation[key] -= 1
    remaining = wanted - sum(allocation.values())
    order = sorted(counts, key=lambda key: (-(quota[key] - allocation[key]), key))
    while remaining > 0:
        progressed = False
        for key in order:
            if remaining and allocation[key] < counts[key]:
                allocation[key] += 1
                remaining -= 1
                progressed = True
        if not progressed:
            break
    return allocation


def _decade(date: dt.date | None) -> str:
    return f"{(date.year // 10) * 10}s" if date else "no date"


def _latest_snapshot(conn: psycopg.Connection) -> str:
    row = conn.execute("SELECT snapshot_id FROM snapshots ORDER BY fetched_at DESC LIMIT 1").fetchone()
    if row is None:
        raise LookupError("no Snapshot yet; run ingest")
    return row[0]
