"""Pipeline commands.

The default Reporter years are `DEFAULT_TAR_YEARS` (see `legal-agent ingest --help`).

legal-agent migrate
legal-agent ingest                            # all metadata + English tars for the default years
legal-agent ingest --tar-years none           # all metadata only
legal-agent ingest --tar-years 1950-2026      # backfill older years (only new tars are fetched)
legal-agent extract-text                      # raw text + Text quality from the latest Snapshot's tars
legal-agent extract-text --tar-years 2020     # one Reporter year
legal-agent clean-text                        # cleaned text, Pinpoint paragraphs, Bench size for all raw text
legal-agent cite                              # Citations + reports/{citations,treatments}-<snapshot>.md
legal-agent cite --workers 1                  # parse with 1 worker (default: one worker per core)
legal-agent mask                              # Masked cases + reports/masked-<snapshot>.md
legal-agent chunk                             # chunks and their section keys in Postgres
legal-agent embed                             # bge-m3 vectors for the chunks, resumable
legal-agent retrieval-eval                    # compare BM25, dense, hybrid, reranker and expansion
legal-agent parsing-eval                      # compare the existing text with up to three Docling parses
legal-agent report                            # write reports/corpus-<snapshot>.md for the latest Snapshot
legal-agent run                               # ingest, extract, clean, cite, chunk and mask, then report
legal-agent run --tar-years 1950-2026         # ... for every Reporter year
"""

from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
from pathlib import Path

import httpx
import psycopg

from indian_sc_judgments_mcp.citations import report as resolution
from indian_sc_judgments_mcp.citations.run import cite
from indian_sc_judgments_mcp.corpus.extract import Extracted
from indian_sc_judgments_mcp.corpus.fetch import DEFAULT_TAR_YEARS
from indian_sc_judgments_mcp.corpus.structure import Structured
from indian_sc_judgments_mcp.search.embedding import check_parity, embed_chunks, pending_texts
from indian_sc_judgments_mcp.search.index import build_chunks
from indian_sc_judgments_mcp.search.models import BgeM3, BgeReranker, choose_device
from legal_agent.clean import clean_texts
from legal_agent.config import Settings
from legal_agent.db.migrate import MIGRATIONS_DIR, migrate
from legal_agent.disk import DiskGuard, LowDisk
from legal_agent.eval.mask import mask_cases
from legal_agent.eval.mask_report import write_masked_report
from legal_agent.eval.parsing_eval import parse_only, parsing_eval, write_parsing_report
from legal_agent.eval.retrieval_eval import (
    IDF_TERM_LIMIT,
    LABELS,
    LATENCY_CASES,
    SAMPLE_SIZE,
    machine_info,
    retrieval_eval,
    write_retrieval_report,
)
from legal_agent.extract import extract_text
from legal_agent.ingest import ingest_corpus
from legal_agent.parsing.docling_reparse import DOCLING_PARSERS, ParserUnavailable
from legal_agent.pipeline import REPORTS_DIR, run_corpus, write_report


def _span(years: tuple[int, ...] | range) -> str:
    return f"{years[0]}-{years[-1]}" if years else "none"


_DEFAULT_TAR_YEARS = _span(DEFAULT_TAR_YEARS)


def tar_years(value: str) -> tuple[int, ...]:
    """`FROM-TO` (inclusive), a single `YEAR`, or `none`."""
    if value.strip().lower() == "none":
        return ()
    m = re.fullmatch(r"\s*(\d{4})\s*(?:-\s*(\d{4})\s*)?", value)
    if not m:
        raise argparse.ArgumentTypeError(f"expected FROM-TO, YEAR or none, got {value!r}")
    start, end = int(m[1]), int(m[2] or m[1])
    if end < start:
        raise argparse.ArgumentTypeError(f"range runs backwards: {value!r}")
    return tuple(range(start, end + 1))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="legal-agent")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("migrate", help="apply pending SQL migrations")
    ingest = commands.add_parser(
        "ingest", help="ingest all judgment metadata and download English tars (resumable, rerun-safe)"
    )
    ingest.add_argument(
        "--tar-years",
        type=tar_years,
        default=tar_years(_DEFAULT_TAR_YEARS),
        metavar="FROM-TO|YEAR|none",
        help=f"Reporter years (bucket partitions, not Decision dates) whose English tar to fetch "
        f"(default {_DEFAULT_TAR_YEARS})",
    )
    extract = commands.add_parser(
        "extract-text",
        help="extract raw text and Text quality from the latest Snapshot's downloaded English tars (no OCR)",
    )
    extract.add_argument(
        "--tar-years",
        type=tar_years,
        default=tar_years(_DEFAULT_TAR_YEARS),
        metavar="FROM-TO|YEAR",
        help=f"Reporter years whose downloaded English tar to extract (default {_DEFAULT_TAR_YEARS})",
    )
    commands.add_parser(
        "clean-text",
        help="clean every extracted raw text; save Pinpoint paragraphs and Bench size (rerun-safe)",
    )
    cite_ = commands.add_parser(
        "cite",
        help="find, save and resolve the Citations of every cleaned Judgment, then write the Resolution"
        " report and the Treatment report to reports/ (rerun-safe)",
    )
    cite_.add_argument(
        "--workers",
        type=int,
        default=None,
        help="worker processes that parse Judgments (default: one worker per core)",
    )
    commands.add_parser(
        "mask",
        help="build the Masked retrieval cases from the Citations (run chunk first; rerun-safe) and write"
        " reports/masked-*.md",
    )
    commands.add_parser(
        "chunk",
        help="build the searchable chunks and their section keys from the cleaned text (rerun-safe)",
    )
    embed = commands.add_parser(
        "embed",
        help="embed the chunks with bge-m3 (resumable; newest Judgments first; needs the models extra)",
    )
    embed.add_argument("--device", choices=["cpu", "cuda"], default=None, help="override the device rule")
    embed.add_argument("--batch-size", type=int, default=8, help="texts in one batch (default 8)")
    embed.add_argument(
        "--since",
        type=dt.date.fromisoformat,
        default=None,
        metavar="YYYY-MM-DD",
        help="embed only Judgments decided on or after this date (default: every year)",
    )
    evaluate = commands.add_parser(
        "retrieval-eval",
        help="run the search configurations on the Masked cases and write reports/retrieval-*.md",
    )
    evaluate.add_argument("--device", choices=["cpu", "cuda"], default=None, help="override the device rule")
    evaluate.add_argument(
        "--sample-size", type=int, default=SAMPLE_SIZE, help="cases for rerank and expansion"
    )
    evaluate.add_argument(
        "--latency-cases", type=int, default=LATENCY_CASES, help="cases timed one at a time"
    )
    evaluate.add_argument("--max-terms", type=int, default=None, help="BM25 terms kept (0: every term)")
    parsing = commands.add_parser(
        "parsing-eval",
        help="re-parse the fixed sample with Docling and write reports/parsing-*.md (needs the models extra)",
    )
    parsing.add_argument(
        "--parsers",
        type=parser_names,
        default=list(DOCLING_PARSERS),
        metavar="PARSER[,PARSER]",
        help="parses to run (default: all; %(default)s)",
    )
    parsing.add_argument("--threads", type=int, default=16, help="CPU threads for a parse (default 16)")
    parsing.add_argument(
        "--parse-only",
        action="store_true",
        help="fill the parse cache and stop, without measuring or writing a report",
    )
    commands.add_parser("report", help="write the run report for the latest Snapshot to reports/")
    run = commands.add_parser(
        "run",
        help=f"ingest, extract-text, clean-text, cite, chunk and mask for English tars, then report"
        f" (default {_DEFAULT_TAR_YEARS})",
    )
    run.add_argument(
        "--tar-years",
        type=tar_years,
        default=tar_years(_DEFAULT_TAR_YEARS),
        metavar="FROM-TO|YEAR",
        help=f"Reporter years whose English tar to ingest and extract (default {_DEFAULT_TAR_YEARS})",
    )
    args = parser.parse_args(argv)

    settings = Settings()
    home = settings.sc_judgments_home
    guard = DiskGuard(home, settings.min_free_gb)
    try:
        return _dispatch(args, settings, home, guard)
    except LowDisk as stop:
        print(str(stop), file=sys.stderr)
        return 3


def _dispatch(args: argparse.Namespace, settings: Settings, home: Path, guard: DiskGuard) -> int:
    with psycopg.connect(settings.database_url, autocommit=True) as conn:
        if args.command == "migrate":
            applied = migrate(conn, MIGRATIONS_DIR)
            print(f"applied {len(applied)} migration(s)" + "".join(f"\n  {name}" for name in applied))
            return 0
        if args.command == "extract-text":
            return _extract_text(conn, home, args.tar_years, guard)
        if args.command == "clean-text":
            return _clean_text(conn, home)
        if args.command == "cite":
            return _cite(conn, home, args.workers)
        if args.command == "mask":
            return _mask(conn, home)
        if args.command == "chunk":
            return _chunk(conn, home)
        if args.command == "embed":
            return _embed(conn, home, guard, args.device, args.batch_size, args.since)
        if args.command == "retrieval-eval":
            return _retrieval_eval(conn, settings, home, args)
        if args.command == "parsing-eval":
            return _parsing_eval(conn, settings, home, args)
        if args.command == "report":
            print(f"report -> {write_report(conn, data_home=home)}")
            return 0
        if args.command == "run":
            with httpx.Client() as client:
                path = run_corpus(conn, client=client, data_home=home, guard=guard, tar_years=args.tar_years)
            print(f"report -> {path}")
            return 0

        with httpx.Client() as client:
            report = ingest_corpus(
                conn,
                client=client,
                data_home=home,
                tar_years=args.tar_years,
                guard=guard,
            )
    print(
        f"snapshot {report.snapshot_id}  ({report.objects} objects, English tars: {_span(report.tar_years)})"
    )
    print(f"manifest {report.manifest_path}")
    print(f"  {'downloaded_bytes':<24}{report.downloaded_bytes}")
    for name, value in report.counts.items():
        print(f"  {name:<24}{value}")
    for path in report.missing_dates:
        print(f"  missing decision_date: {path}", file=sys.stderr)
    for path, raw in report.bad_dates.items():
        print(f"  bad decision_date {raw!r}: {path}", file=sys.stderr)
    return 0


def _extract_text(conn: psycopg.Connection, home: Path, years: tuple[int, ...], guard: DiskGuard) -> int:
    def progress(year: int, extracted: Extracted) -> None:
        if extracted.error:
            print(f"  {year} unreadable PDF {extracted.path}: {extracted.error}", file=sys.stderr)

    report = extract_text(conn, data_home=home, years=years, progress=progress, guard=guard)
    print(f"raw text for Reporter years {_span(years)} (Snapshot {report.snapshot_id[:12]})")
    print(f"  -> {home / 'text' / 'raw'}")
    for name, value in report.counts.items():
        print(f"  {name:<24}{value}")
    for name in report.missing_from_tar:
        print(f"  in index, not in tar: {name}", file=sys.stderr)
    for path in report.cross_year_duplicates:
        print(f"  in two years' tars, counted once: {path}", file=sys.stderr)
    return 0


def _clean_text(conn: psycopg.Connection, home: Path) -> int:
    def progress(result: Structured) -> None:
        if result.error:
            print(f"  {result.path}: {result.error}", file=sys.stderr)

    report = clean_texts(conn, data_home=home, progress=progress)
    print(f"cleaned text -> {home / 'text' / 'clean'}")
    for name, value in report.counts.items():
        print(f"  {name:<24}{value}")
    return 0


def _mask(conn: psycopg.Connection, home: Path) -> int:
    migrate(conn, MIGRATIONS_DIR)
    try:
        report = mask_cases(conn, data_home=home)
    except LookupError as missing:
        print(str(missing), file=sys.stderr)
        return 2
    print(f"report -> {write_masked_report(conn, report, REPORTS_DIR)}")
    print(f"masked cases -> table masked_cases (Snapshot {report.snapshot_id[:12]})")
    print(f"  {'cases':<24}{report.cases}")
    print(f"  {'gold_judgments':<24}{report.gold_judgments}")
    for name, value in {**report.dropped, **report.excluded}.items():
        print(f"  {name:<24}{value}")
    return 0


def _chunk(conn: psycopg.Connection, home: Path) -> int:
    migrate(conn, MIGRATIONS_DIR)
    report = build_chunks(conn, data_home=home)
    print(f"chunks -> table chunks (Snapshot {report.snapshot_id[:12]})")
    print(f"  {'judgments':<24}{report.judgments}")
    print(f"  {'chunks':<24}{report.chunks}")
    for path, error in report.errors.items():
        print(f"  {path}: {error}", file=sys.stderr)
    return 0


def _embed(
    conn: psycopg.Connection,
    home: Path,
    guard: DiskGuard,
    device: str | None,
    batch_size: int,
    since: dt.date | None = None,
) -> int:
    migrate(conn, MIGRATIONS_DIR)
    chosen = choose_device(device)
    model = "bge-m3"

    def make_model(where: str) -> BgeM3:
        return BgeM3(where)

    if chosen == "cuda":
        marker = home / "embed" / f"{model}-{chosen}.ok"
        if not marker.exists():
            texts = pending_texts(conn, limit=100, model_name=model)
            if texts:
                difference = check_parity(make_model, texts)
                marker.parent.mkdir(parents=True, exist_ok=True)
                marker.write_text(f"max cosine difference {difference:.6f}\n", encoding="utf-8")
                print(f"CPU/GPU parity: max cosine difference {difference:.6f}")

    def progress(done: int, total: int, rate: float, where: str) -> None:
        print(f"  {done}/{total} chunks  {total - done} left  {rate:.1f}/s  {where}")

    report = embed_chunks(
        conn,
        data_home=home,
        make_model=make_model,
        device=chosen,
        model_name=model,
        batch_size=batch_size,
        guard=guard,
        progress=progress,
        since=since,
    )
    print(f"embedded {report.embedded} chunk(s) in {report.batches} batch(es) on {report.device}")
    print(f"  {'seconds':<24}{report.seconds:.1f}")
    print(f"  {'pending at start':<24}{report.pending}")
    return 0


def _retrieval_eval(
    conn: psycopg.Connection, settings: Settings, home: Path, args: argparse.Namespace
) -> int:
    migrate(conn, MIGRATIONS_DIR)
    chosen = choose_device(args.device)
    model = BgeM3(chosen)
    reranker = BgeReranker(chosen)

    def embed(text: str) -> list[float]:
        return model.encode([text])[0]

    def run(max_terms: int):
        return retrieval_eval(
            conn,
            data_home=home,
            dsn=settings.database_url,
            embed=embed,
            reranker=reranker,
            sample_size=args.sample_size,
            latency_cases=args.latency_cases,
            max_terms=max_terms,
            machine={"device": chosen, **machine_info()},
        )

    max_terms = args.max_terms if args.max_terms is not None else settings.bm25_max_terms
    report = run(max_terms)
    if (
        not max_terms
        and max(
            (p95 for stages in report.latency.values() if (p95 := stages.get("bm25", (0, 0))[1])),
            default=0,
        )
        > 1.0
    ):
        max_terms = IDF_TERM_LIMIT
        print("BM25 p95 latency is over 1 second; rerunning with the 32 rarest terms")
        report = run(max_terms)
    path = write_retrieval_report(conn, report, REPORTS_DIR, data_home=home)
    print(f"report -> {path}")
    print(f"  {'used cases':<24}{report.cases_used}")
    print(f"  {'left out':<24}{report.cases_excluded}")
    for config in report.outcomes:
        print(f"  {config:<24}{LABELS[config]}")
    return 0


def parser_names(value: str) -> list[str]:
    """A comma-separated list of parse names, checked against the ticket's parses."""
    names = [name.strip() for name in value.split(",") if name.strip()]
    unknown = [name for name in names if name not in DOCLING_PARSERS]
    if unknown:
        raise argparse.ArgumentTypeError(
            f"unknown parser(s) {', '.join(unknown)}; choose from {', '.join(DOCLING_PARSERS)}"
        )
    return names or list(DOCLING_PARSERS)


def _parsing_eval(conn: psycopg.Connection, settings: Settings, home: Path, args) -> int:
    from legal_agent.parsing.docling_reparse import (
        SAMPLE_PATH,
        VLM_SAMPLE_PATH,
        build_parser,
        read_sample,
        read_vlm_sample,
    )

    migrate(conn, MIGRATIONS_DIR)
    sample = read_sample(SAMPLE_PATH)
    vlm_sample = read_vlm_sample(VLM_SAMPLE_PATH)
    parsers = []
    skipped: dict[str, str] = {}
    for name in args.parsers:
        try:
            parsers.append(build_parser(name, threads=args.threads))
        except ParserUnavailable as unavailable:
            skipped[name] = str(unavailable)
    if args.parse_only:
        runs = parse_only(
            conn,
            data_home=home,
            parsers=parsers,
            sample_path=SAMPLE_PATH,
            vlm_sample_path=VLM_SAMPLE_PATH,
        )
        for name, run in runs.items():
            print(f"  {name:<24}parsed {run.parsed}, skipped {run.skipped}, errors {len(run.errors)}")
        for name, reason in skipped.items():
            print(f"  {name:<24}{reason}")
        return 0
    report = parsing_eval(
        conn,
        data_home=home,
        dsn=settings.database_url,
        parsers=parsers,
        sample_path=SAMPLE_PATH,
        vlm_sample_path=VLM_SAMPLE_PATH,
        skipped=skipped,
    )
    path = write_parsing_report(conn, report, REPORTS_DIR)
    print(f"report -> {path}")
    print(f"  {'sample':<24}{len(sample)}")
    print(f"  {'vision subset':<24}{len(vlm_sample)}")
    for name, run in report.reparse.items():
        print(f"  {name:<24}parsed {run.parsed}, skipped {run.skipped}, errors {len(run.errors)}")
    for name, reason in report.skipped.items():
        print(f"  {name:<24}{reason}")
    return 0


def _cite(conn: psycopg.Connection, home: Path, workers: int | None) -> int:
    migrate(conn, MIGRATIONS_DIR)
    report = cite(conn, data_home=home, workers=workers)
    print("citations -> table citations")
    print(f"report -> {resolution.write_report(conn, report, REPORTS_DIR)}")
    print(f"report -> {resolution.write_treatment_report(conn, report, REPORTS_DIR)}")
    for name, value in report.counts.items():
        print(f"  {name:<28}{value}")
    print("seconds")
    for phase, seconds in report.seconds.items():
        print(f"  {phase:<28}{seconds:.1f}")
    for path, error in report.errors.items():
        print(f"  {path}: {error}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
