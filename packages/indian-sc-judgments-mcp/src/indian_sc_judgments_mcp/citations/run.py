"""The `cite` run: parse every cleaned Judgment, save its Citations, resolve them, then keep a pattern
Treatment for each Resolved Citation and a `headnote` Treatment for each Resolved case of a headnote label.

Worker processes parse the Judgments, in batches. One transaction deletes and reinserts the Citations
and pattern Treatments of each batch. So a failed run never leaves a Judgment's Citations half written.
`headnote` Treatments need the Resolutions, so one later transaction writes them. A run that fails before
that step leaves no `headnote` Treatments. A rerun writes them again. A rerun gives the
same rows (ids aside). The number of workers does not change the rows.
A Judgment that fails to parse (its cleaned file missing or changed since clean-text) is recorded in
the report, loses its old Citations and is skipped. Each row is stamped with the Snapshot its cleaned
text came from (`clean_snapshot_id`) and `EXTRACTOR_VERSION`.
"""

from __future__ import annotations

import hashlib
import multiprocessing as mp
import os
import time
from collections import Counter, defaultdict
from collections.abc import Iterator
from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from functools import partial
from pathlib import Path

import psycopg

from indian_sc_judgments_mcp.citations import EXTRACTOR_VERSION
from indian_sc_judgments_mcp.citations.crosswalk import build_crosswalk, resolve_by_crosswalk
from indian_sc_judgments_mcp.citations.extract import Parsed, parse_judgment
from indian_sc_judgments_mcp.citations.resolve import resolve_by_name, resolve_by_parallel, resolve_by_string
from indian_sc_judgments_mcp.citations.short_names import resolve_by_link
from indian_sc_judgments_mcp.corpus.parse import Opinion, Paragraph
from indian_sc_judgments_mcp.corpus.structure import clean_text_path
from indian_sc_judgments_mcp.treatment.headnotes import HeadnoteLabel
from indian_sc_judgments_mcp.treatment.patterns import by_citation

# The Citation columns `_save` writes, in its row order. `id` and `refers_to` come first: `_save`
# reserves the ids itself, so a Supra mention's `refers_to` is known before the rows are written.
_COLUMNS = (
    "id, refers_to, citing_path, raw, category, reporter, canon, year, supp, volume, page, opinion,"
    " paragraph, char_start, char_end, parallel_group, case_name, cited_paragraph, cited_author, candidates,"
    " snapshot_id, extractor_version"
)
_BATCH = 500  # Judgments read, parsed and written together, in one transaction


@dataclass
class CiteReport:
    counts: dict[str, int]
    errors: dict[str, str] = field(default_factory=dict)  # path -> error
    seconds: dict[str, float] = field(default_factory=dict)  # phase -> wall time


@dataclass(frozen=True)
class _Job:
    """All a worker needs to parse one Judgment. It holds no database connection."""

    clean_path: Path
    sha256: str
    path: str
    case_id: str | None
    title: str | None
    opinions: list[tuple]  # rows of `opinions`
    paragraphs: list[tuple]  # rows of `paragraphs`


def cite(conn: psycopg.Connection, *, data_home: Path, workers: int | None = None) -> CiteReport:
    """Run on every cleaned Judgment. `workers` worker processes parse the Judgments. The default is one
    worker per core. With 1, this process parses them. The caller applies the migrations first."""
    workers = (os.cpu_count() or 1) if workers is None else workers
    if workers < 1:
        raise ValueError(f"workers must be 1 or more, got {workers}")
    report = CiteReport(counts={})
    clock = partial(_timed, report.seconds)
    # COPY cannot set the GENERATED ALWAYS `id`, so `_save` copies into this table first.
    # ON COMMIT DELETE ROWS empties it after each batch; `conn` must be in autocommit mode.
    conn.execute("CREATE TEMP TABLE IF NOT EXISTS cite_rows (LIKE citations) ON COMMIT DELETE ROWS")
    with clock("read"):
        todo = conn.execute(
            "SELECT path, case_id, title, clean_text_sha256, clean_snapshot_id FROM judgments"
            " WHERE clean_text_sha256 IS NOT NULL ORDER BY path"
        ).fetchall()
    tally: Counter[str] = Counter()
    sentences: list[list[int]] = []  # the Citation ids inside each Treatment sentence that holds one
    headnotes: list[HeadnoteLabel] = []  # with Citation ids in place of indexes
    # spawn: a worker starts clean, with no copy of this process's connection.
    pool = ProcessPoolExecutor(workers, mp_context=mp.get_context("spawn")) if workers > 1 else None
    try:
        for at in range(0, len(todo), _BATCH):
            batch = todo[at : at + _BATCH]
            with clock("read"):
                jobs = _jobs(conn, data_home, batch)
            with clock("parse"):
                # chunksize: send jobs 8 at a time, to cut the cost of passing each one to a worker.
                results = list(pool.map(_parse, jobs, chunksize=8) if pool else map(_parse, jobs))
            saved = []
            for (path, *_, snapshot_id), parsed in zip(batch, results, strict=True):
                if isinstance(parsed, str):  # one bad Judgment must not stop the run
                    report.errors[path] = parsed
                    parsed = Parsed([], [], [])
                else:
                    tally["judgments"] += 1
                    tally["citations"] += len(parsed.citations)
                    tally["treatment_sentences"] += len(parsed.treatments)
                    tally["multi_case"] += sum(t.label == "multi_case" for t in parsed.treatments)
                    tally["appeal_outcomes"] += sum(h.label is None for h in parsed.headnotes)
                    tally["headnote_judgments"] += any(h.label for h in parsed.headnotes)
                saved.append((path, snapshot_id, parsed))
            with clock("write"):
                ids = _save(conn, saved)
            sentences += (
                [own[i] for i in t.citations]
                for own, (*_, parsed) in zip(ids, saved, strict=True)
                for t in parsed.treatments
                if t.citations
            )
            headnotes += (
                replace(h, cases=tuple(tuple(own[i] for i in case) for case in h.cases))
                for own, (*_, parsed) in zip(ids, saved, strict=True)
                for h in parsed.headnotes
                if h.label
            )
    finally:
        if pool:
            pool.shutdown()
    for step in (resolve_by_string, resolve_by_parallel):
        with clock(step.__name__):
            step(conn)
    with clock("build_crosswalk"):
        crosswalk, dropped = build_crosswalk(conn)  # needs `string` and `parallel` done for every Judgment
    # `resolve_by_link` copies the Resolutions before it, so it runs last.
    for step in (resolve_by_crosswalk, resolve_by_name, resolve_by_link):
        with clock(step.__name__):
            step(conn)
    # Every Citation got a pattern Treatment when saved; only Resolved ones keep it.
    with clock("drop_unresolved_treatments"):
        conn.execute(
            "DELETE FROM treatments t USING citations c"
            " WHERE t.citation_id = c.id AND c.cited_path IS NULL AND t.source = 'pattern'"
        )
    resolved = {i for (i,) in conn.execute("SELECT id FROM citations WHERE cited_path IS NOT NULL")}
    with clock("headnote_treatments"):
        unresolved = _save_headnotes(conn, headnotes, resolved)
    report.counts = {
        "judgments": tally["judgments"],
        "errors": len(report.errors),
        "citations": tally["citations"],
        "resolved": len(resolved),
        "crosswalk": crosswalk,
        "crosswalk_dropped": dropped,
        "multi_case": tally["multi_case"],
        "treatment_sentences": tally["treatment_sentences"],
        # Linked: the sentence holds a Resolved Citation, so it names a Cited Judgment.
        "treatment_sentences_linked": sum(any(i in resolved for i in ids) for ids in sentences),
        "headnote_unresolved": unresolved,
        "appeal_outcomes": tally["appeal_outcomes"],
        "headnote_judgments": tally["headnote_judgments"],
    }
    return report


def _save_headnotes(conn: psycopg.Connection, headnotes: list[HeadnoteLabel], resolved: set[int]) -> int:
    """Give each case of each headnote label one `headnote` Treatment, on the case's first Resolved
    Citation. A case with no Resolved Citation gets no row. Returns the number of these cases.
    The rows are deleted with their Citation (ON DELETE CASCADE). Thus a rerun rebuilds them."""
    unresolved = 0
    with (
        conn.cursor() as cur,
        conn.transaction(),
        cur.copy(
            "COPY treatments (citation_id, label, source, version, char_start, char_end) FROM STDIN"
        ) as copy,
    ):
        for h in headnotes:
            for case in h.cases:
                if (first := next((i for i in case if i in resolved), None)) is None:
                    unresolved += 1
                else:
                    copy.write_row((first, h.label, "headnote", EXTRACTOR_VERSION, h.start, h.end))
    return unresolved


@contextmanager
def _timed(seconds: dict[str, float], phase: str) -> Iterator[None]:
    """Add the wall time of the block to `seconds[phase]`."""
    start = time.perf_counter()
    try:
        yield
    finally:
        seconds[phase] = seconds.get(phase, 0.0) + time.perf_counter() - start


def _jobs(conn: psycopg.Connection, data_home: Path, batch: list[tuple]) -> list[_Job]:
    """The batch's Opinions and paragraphs in two queries, one job per Judgment."""
    paths = [row[0] for row in batch]
    opinions, paragraphs = defaultdict(list), defaultdict(list)
    for path, *row in conn.execute(
        "SELECT path, number, author, char_start, char_end FROM opinions WHERE path = ANY(%s)"
        " ORDER BY path, number",
        [paths],
    ):
        opinions[path].append(tuple(row))
    for path, *row in conn.execute(
        "SELECT path, ordinal, number, char_start, char_end, opinion FROM paragraphs WHERE path = ANY(%s)"
        " ORDER BY path, ordinal",
        [paths],
    ):
        paragraphs[path].append(tuple(row))
    return [
        _Job(clean_text_path(data_home, path), sha256, path, case_id, title, opinions[path], paragraphs[path])
        for path, case_id, title, sha256, _ in batch
    ]


def _parse(job: _Job) -> Parsed | str:
    """Parse one Judgment, in a worker or in this process. Returns the error text if it fails."""
    try:
        data = job.clean_path.read_bytes()
        if hashlib.sha256(data).hexdigest() != job.sha256:
            raise ValueError("cleaned text changed since clean-text; rerun clean-text")
        text = data.decode("utf-8")
        opinions = [Opinion(*row) for row in job.opinions]
        paragraphs = [
            Paragraph(ordinal, number, start, end, text[start:end], opinion)
            for ordinal, number, start, end, opinion in job.paragraphs
        ]
        return parse_judgment(text, opinions, paragraphs, path=job.path, case_id=job.case_id, title=job.title)
    except Exception as e:
        return f"{type(e).__name__}: {e}"


def _save(conn: psycopg.Connection, batch: list[tuple[str, str, Parsed]]) -> list[list[int]]:
    """In one transaction, replace each Judgment's Citations and their pattern Treatments (which go with
    them). Takes (path, snapshot_id, parsed) per Judgment. Returns each Judgment's new Citation ids, in
    the order of its `parsed.citations`."""
    total = sum(len(parsed.citations) for *_, parsed in batch)
    with conn.transaction():
        # Ids in parse order, as one insert per Citation gave them.
        reserved = sorted(
            i
            for (i,) in conn.execute(
                "SELECT nextval(pg_get_serial_sequence('citations', 'id')) FROM generate_series(1, %s)",
                [total],
            )
        )
        conn.execute("DELETE FROM citations WHERE citing_path = ANY(%s)", [[path for path, *_ in batch]])
        ids, at = [], 0
        with conn.cursor() as cur:
            with cur.copy(f"COPY cite_rows ({_COLUMNS}) FROM STDIN") as copy:
                for path, snapshot_id, parsed in batch:
                    own = reserved[at : at + len(parsed.citations)]
                    at += len(own)
                    ids.append(own)
                    for i, c in zip(own, parsed.citations, strict=True):
                        copy.write_row((
                            i, None if c.refers_to is None else own[c.refers_to], path, c.raw, c.category,
                            c.reporter, c.canon, c.year, c.supp, c.volume, c.page, c.opinion, c.paragraph,
                            c.start, c.end, c.group, c.case_name, c.cited_paragraph, c.cited_author,
                            c.matches if c.matches and c.matches > 1 else None, snapshot_id,
                            EXTRACTOR_VERSION,
                        ))  # fmt: skip
            cur.execute(
                f"INSERT INTO citations ({_COLUMNS}) OVERRIDING SYSTEM VALUE SELECT {_COLUMNS} FROM cite_rows"
            )
            with cur.copy(
                "COPY treatments (citation_id, label, source, version, char_start, char_end) FROM STDIN"
            ) as copy:
                for own, (*_, parsed) in zip(ids, batch, strict=True):
                    labelled = by_citation(parsed.treatments)
                    for n, i in enumerate(own):
                        t = labelled.get(n)
                        copy.write_row(
                            (i, t.label, "pattern", EXTRACTOR_VERSION, t.start, t.end)
                            if t
                            else (i, "neutral", "pattern", EXTRACTOR_VERSION, None, None)
                        )
    return ids
