"""`legal-agent retrieval-eval`: run each search setup on the Masked cases and compare them (ticket 15).

BM25, dense and hybrid run on every eligible case. The reranker and graph expansion run on one
stable-hash sample of at most 2,000 cases. Eligibility is the same for every setup: every Gold
Judgment belongs to the fully embedded set. The report gives each metric with a bootstrap interval,
the paired gains, results by decade, HNSW recall against exact search, latency, and disk use.
Only the latency section is machine-dependent.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import hashlib
import os
import platform
import statistics
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import psycopg

from indian_sc_judgments_mcp.search import dense
from indian_sc_judgments_mcp.search.chunk import CHUNKER_VERSION
from indian_sc_judgments_mcp.search.rerank import Reranker
from indian_sc_judgments_mcp.search.result import SearchResult
from indian_sc_judgments_mcp.search.section_keys import section_keys
from indian_sc_judgments_mcp.search.service import assemble_judgments, search_judgments
from legal_agent.db.corpus import snapshot_manifest
from legal_agent.disk import disk_use, disk_use_lines
from legal_agent.eval.masking import DISTINCTIVE_MIN_LETTERS, leaks_gold_word
from legal_agent.eval.metrics import (
    bootstrap_ci,
    mrr,
    ndcg_at_k,
    paired_bootstrap,
    recall_at_k,
)

ALL_CASE_CONFIGS = ("bm25", "dense", "hybrid")
SAMPLE_CONFIGS = ("hybrid", "hybrid+rerank", "hybrid+rerank+expand")
_RERANK_CONFIGS = {"hybrid+rerank", "hybrid+rerank+expand"}
_EXPAND_CONFIGS = {"hybrid+rerank+expand"}
LABELS = {
    "bm25": "BM25",
    "dense": "Dense",
    "hybrid": "Hybrid",
    "hybrid+rerank": "Hybrid + reranker",
    "hybrid+rerank+expand": "Hybrid + reranker + graph expansion",
}
METRICS = ("recall@50", "nDCG@10", "MRR")
_CHUNK_LIMIT = 1000
SAMPLE_SIZE = 2_000
LATENCY_CASES = 200
IDF_TERM_LIMIT = 32
WARMUP = 10


@dataclass(frozen=True)
class Case:
    case_id: str
    query: str
    as_of_date: dt.date
    gold: tuple[str, ...]
    citing_decade: str
    text_quality: str | None
    may_leak: bool = False

    def score(self, ranked: Sequence[str]) -> dict[str, float]:
        gold = set(self.gold)
        return {
            "recall@50": recall_at_k(ranked, gold, 50),
            "nDCG@10": ndcg_at_k(ranked, gold, 10),
            "MRR": mrr(ranked, gold),
        }


@dataclass(frozen=True)
class Outcome:
    case_id: str
    ranked: tuple[str, ...]
    timings: dict[str, float]


@dataclass
class RetrievalReport:
    snapshot_id: str
    searchable: int
    first_date: dt.date | None
    last_date: dt.date | None
    cases: dict[str, Case]
    cases_total: int
    cases_excluded: int
    outcomes: dict[str, dict[str, Outcome]]
    sample_ids: tuple[str, ...]
    sample_size: int
    gold_decades: dict[str, str]
    hnsw_recall: float
    statute_share: float
    # Judgments the safety-net check removed because a chunk was not embedded. The channels already
    # restrict themselves, so this is 0 or near 0 (verification 1, fix 4).
    checked_removed: int = 0
    max_terms: int = 0
    latency: dict[str, dict[str, tuple[float, float]]] = field(default_factory=dict)
    latency_cases: int = 0
    machine: dict[str, str] = field(default_factory=dict)

    @property
    def cases_used(self) -> int:
        return len(self.cases)

    @property
    def cases_may_leak(self) -> int:
        return sum(case.may_leak for case in self.cases.values())


def retrieval_eval(
    conn: psycopg.Connection,
    *,
    data_home: Path,
    dsn: str,
    embed: Callable[[str], Sequence[float]],
    reranker: Reranker | None,
    sample_size: int = SAMPLE_SIZE,
    latency_cases: int = LATENCY_CASES,
    warmup: int = WARMUP,
    model_name: str = "bge-m3",
    max_terms: int = 0,
    machine: dict[str, str] | None = None,
) -> RetrievalReport:
    """Run every configuration. The caller makes the models and applies migrations first."""
    return asyncio.run(
        _retrieval_eval(
            conn,
            data_home=data_home,
            dsn=dsn,
            embed=embed,
            reranker=reranker,
            sample_size=sample_size,
            latency_cases=latency_cases,
            warmup=warmup,
            model_name=model_name,
            max_terms=max_terms,
            machine=machine,
        )
    )


async def _retrieval_eval(
    conn: psycopg.Connection,
    *,
    data_home: Path,
    dsn: str,
    embed: Callable[[str], Sequence[float]],
    reranker: Reranker | None,
    sample_size: int,
    latency_cases: int,
    warmup: int,
    model_name: str,
    max_terms: int,
    machine: dict[str, str] | None,
) -> RetrievalReport:
    snapshot_id, total_cases, all_cases = _load_cases(conn)
    searchable, first_date, last_date = _searchable(conn, model_name)
    eligible = [c for c in all_cases if set(c.gold) <= searchable]
    sample = stable_sample(eligible, sample_size)

    outcomes: dict[str, dict[str, Outcome]] = {}
    removed = [0]
    for config in ALL_CASE_CONFIGS:
        outcomes[config] = await _run(config, eligible, dsn, embed, reranker, max_terms, searchable, removed)
    if reranker is not None:
        for config in SAMPLE_CONFIGS[1:]:
            outcomes[config] = await _run(
                config, sample, dsn, embed, reranker, max_terms, searchable, removed
            )

    hnsw = await _hnsw_recall(sample, dsn, embed, searchable)
    latency = (
        await _latency(sample, dsn, embed, reranker, latency_cases, warmup, searchable)
        if reranker is not None
        else ({}, 0)
    )
    gold_decades = _gold_decades(conn, {path for case in eligible for path in case.gold})
    return RetrievalReport(
        snapshot_id=snapshot_id,
        searchable=len(searchable),
        first_date=first_date,
        last_date=last_date,
        cases={c.case_id: c for c in eligible},
        cases_total=total_cases,
        cases_excluded=total_cases - len(eligible),
        outcomes=outcomes,
        sample_ids=tuple(c.case_id for c in sample),
        sample_size=sample_size,
        gold_decades=gold_decades,
        hnsw_recall=hnsw,
        statute_share=_statute_share(eligible),
        checked_removed=removed[0],
        max_terms=max_terms,
        latency=latency[0],
        latency_cases=latency[1],
        machine=machine or {"device": "unknown", **machine_info()},
    )


def _load_cases(conn: psycopg.Connection) -> tuple[str, int, list[Case]]:
    snapshot_id = snapshot_manifest(conn)["snapshot_id"]
    rows = conn.execute(
        "SELECT case_id, query, as_of_date, gold, text_quality FROM masked_cases"
        " WHERE snapshot_id = %s ORDER BY case_id",
        [snapshot_id],
    ).fetchall()
    parties = _gold_parties(conn, {path for _cid, _q, _date, gold, _quality in rows for path in gold})
    cases: list[Case] = []
    for case_id, query, as_of, gold, quality in rows:
        names = [name for path in gold for name in parties.get(path, ()) if name]
        cases.append(
            Case(
                case_id,
                query,
                as_of,
                tuple(gold),
                _decade(as_of),
                quality,
                leaks_gold_word(query, names),
            )
        )
    return snapshot_id, len(cases), cases


def _gold_parties(conn: psycopg.Connection, paths: set[str]) -> dict[str, tuple[str | None, str | None]]:
    """(petitioner, respondent) for each Gold Judgment, for the *may leak* flag."""
    if not paths:
        return {}
    rows = conn.execute(
        "SELECT path, petitioner, respondent FROM judgments WHERE path = ANY(%s)", [sorted(paths)]
    ).fetchall()
    return {path: (petitioner, respondent) for path, petitioner, respondent in rows}


def _searchable(conn: psycopg.Connection, model_name: str) -> tuple[set[str], dt.date | None, dt.date | None]:
    """Judgments whose every chunk has a vector from `model_name` and the current chunker."""
    rows = conn.execute(
        "SELECT c.path, min(c.decision_date), max(c.decision_date) FROM chunks c"
        " LEFT JOIN chunk_vectors v ON v.chunk_id = c.chunk_id"
        " GROUP BY c.path"
        " HAVING bool_and(v.chunk_id IS NOT NULL AND v.embed_model = %s AND v.chunker_version = %s)",
        [model_name, CHUNKER_VERSION],
    ).fetchall()
    dates = [date for _path, low, high in rows for date in (low, high) if date is not None]
    return {path for path, _low, _high in rows}, min(dates, default=None), max(dates, default=None)


def stable_sample(cases: Sequence[Case], size: int) -> list[Case]:
    """The first `size` cases by the stable hash of `case_id`."""
    return sorted(cases, key=lambda c: hashlib.md5(c.case_id.encode()).hexdigest())[:size]


async def _run(
    config: str,
    cases: Sequence[Case],
    dsn: str,
    embed: Callable[[str], Sequence[float]],
    reranker: Reranker | None,
    max_terms: int,
    searchable: set[str],
    removed: list[int] | None = None,
) -> dict[str, Outcome]:
    found: dict[str, Outcome] = {}
    for case in cases:
        result = await search_one(
            config, case.query, case.as_of_date, dsn, embed, reranker, max_terms, embedded_only=True
        )
        kept = [j for j in result.judgments if j.path in searchable]
        if removed is not None:
            removed[0] += len(result.judgments) - len(kept)
        found[case.case_id] = Outcome(case.case_id, tuple(j.path for j in kept), dict(result.timings))
    return found


async def search_one(
    config: str,
    query: str,
    as_of_date: dt.date,
    dsn: str,
    embed: Callable[[str], Sequence[float]],
    reranker: Reranker | None = None,
    max_terms: int = 0,
    embedded_only: bool = False,
) -> SearchResult:
    """One configuration on one query, through `search_judgments`."""
    if config == "bm25":

        async def bm25_channel():
            return await asyncio.to_thread(_bm25_chunks, dsn, query, as_of_date, max_terms, embedded_only)

        return await search_judgments(
            query,
            as_of_date,
            dsn=dsn,
            channels=[bm25_channel],
            channel_names=["bm25"],
        )
    if config == "dense":

        async def dense_channel():
            return await asyncio.to_thread(_dense_chunks, dsn, embed(query), as_of_date, False)

        return await search_judgments(
            query,
            as_of_date,
            dsn=dsn,
            channels=[dense_channel],
            channel_names=["dense"],
        )
    return await search_judgments(
        query,
        as_of_date,
        mode="hybrid",
        dsn=dsn,
        embed=embed,
        bm25_max_terms=max_terms or None,
        graph_expansion=config in _EXPAND_CONFIGS,
        reranker=reranker if config in _RERANK_CONFIGS else None,
        embedded_only=embedded_only,
    )


def _bm25_chunks(dsn: str, query: str, as_of_date: dt.date, max_terms: int, embedded_only: bool = False):
    from indian_sc_judgments_mcp.search import bm25

    with psycopg.connect(dsn, autocommit=True) as conn:
        return bm25.search(
            conn,
            query,
            as_of_date,
            limit=_CHUNK_LIMIT,
            max_terms=max_terms or None,
            embedded_only=embedded_only,
        )


def _dense_chunks(dsn: str, vector: Sequence[float], as_of_date: dt.date, exact: bool):
    with psycopg.connect(dsn, autocommit=True) as conn:
        return dense.search(conn, vector, as_of_date, limit=_CHUNK_LIMIT, exact=exact)


async def _hnsw_recall(
    cases: Sequence[Case], dsn: str, embed: Callable[[str], Sequence[float]], searchable: set[str]
) -> float:
    """The mean share of each exact top-50 that HNSW also returns, on the sample."""
    overlaps: list[float] = []
    for case in cases:
        vector = embed(case.query)
        approximate = await asyncio.to_thread(
            _dense_judgments, dsn, vector, case.as_of_date, False, searchable
        )
        exact = await asyncio.to_thread(_dense_judgments, dsn, vector, case.as_of_date, True, searchable)
        if exact:
            overlaps.append(len(set(approximate) & set(exact)) / len(set(exact)))
    return statistics.fmean(overlaps) if overlaps else 0.0


def _dense_judgments(dsn: str, vector, as_of_date: dt.date, exact: bool, searchable: set[str]) -> list[str]:
    with psycopg.connect(dsn, autocommit=True) as conn:
        hits = dense.search(conn, vector, as_of_date, limit=_CHUNK_LIMIT, exact=exact)
    return [j.path for j in assemble_judgments(hits) if j.path in searchable][:50]


async def _latency(
    cases: Sequence[Case],
    dsn: str,
    embed: Callable[[str], Sequence[float]],
    reranker: Reranker,
    latency_cases: int,
    warmup: int,
    searchable: set[str],
) -> tuple[dict[str, dict[str, tuple[float, float]]], int]:
    chosen = list(cases[:warmup])
    chosen += list(cases[warmup : warmup + latency_cases])
    stages: dict[str, dict[str, list[float]]] = {c: defaultdict(list) for c in SAMPLE_CONFIGS[1:]}
    for index, case in enumerate(chosen):
        for config in SAMPLE_CONFIGS[1:]:
            result = await search_one(
                config, case.query, case.as_of_date, dsn, embed, reranker, embedded_only=True
            )
            if index >= warmup:
                for stage, seconds in result.timings.items():
                    stages[config][stage].append(seconds)
    report = {
        config: {
            stage: (float(np.percentile(values, 50)), float(np.percentile(values, 95)))
            for stage, values in by_stage.items()
            if values
        }
        for config, by_stage in stages.items()
    }
    return report, max(0, len(chosen) - warmup)


def _statute_share(cases: Sequence[Case]) -> float:
    return sum(bool(section_keys(c.query)) for c in cases) / len(cases) if cases else 0.0


def _gold_decades(conn: psycopg.Connection, paths: set[str]) -> dict[str, str]:
    if not paths:
        return {}
    rows = conn.execute(
        "SELECT path, decision_date FROM judgments WHERE path = ANY(%s)", [sorted(paths)]
    ).fetchall()
    return {path: _decade(date) for path, date in rows if date is not None}


def _decade(date: dt.date | None) -> str:
    return f"{(date.year // 10) * 10}s" if date else "no date"


def machine_info() -> dict[str, str]:
    cpu = platform.processor() or _cpu_model()
    load = ", ".join(f"{x:.2f}" for x in os.getloadavg()) if hasattr(os, "getloadavg") else "unknown"
    try:
        import torch

        threads = str(torch.get_num_threads())
    except Exception:
        threads = str(os.cpu_count() or 1)
    return {"cpu": cpu, "threads": threads, "load": load}


def _cpu_model() -> str:
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.machine() or "unknown"


def write_retrieval_report(
    conn: psycopg.Connection,
    report: RetrievalReport,
    reports_dir: Path,
    *,
    data_home: Path | None = None,
) -> Path:
    """`reports/retrieval-<snapshot_id[:12]>.md`. No timestamps outside the latency section."""
    configs = list(report.outcomes)
    sample = [report.cases[cid] for cid in report.sample_ids]
    flagged_note = (
        f"Cases whose query still holds a Gold party word ({DISTINCTIVE_MIN_LETTERS} or more letters,"
        f" not Generic): {report.cases_may_leak} of {report.cases_used}"
        f" ({report.cases_may_leak / report.cases_used:.1%})."
        if report.cases_used
        else "Cases whose query still holds a Gold party word: 0 of 0."
    )
    lines = [
        f"# Retrieval comparison: Snapshot `{report.snapshot_id}`",
        "",
        f"All configurations search the same {report.searchable} Judgments whose every chunk has a"
        f" vector. Decision dates {_span(report.first_date, report.last_date)}."
        " Decades are by Decision date.",
        "",
        f"Masked cases: {report.cases_total}. Used: {report.cases_used}. Left out because a Gold"
        f" Judgment is outside the fully embedded set: {report.cases_excluded}.",
        "",
        "Every channel reads only chunks with a vector. The Judgment-level check removed"
        f" {report.checked_removed} ranked results across all configurations that no channel should"
        " have returned (expected 0).",
        "",
        "## Configurations",
        "",
        "BM25, dense and hybrid ran on every used case. Hybrid, hybrid plus reranker and plus graph"
        f" expansion ran on one stable-hash sample of {len(sample)} cases (requested"
        f" {report.sample_size:,}).",
        "",
        "The citation-string part of the exact-match channel has no effect on Masked cases: every"
        " Citation span is `[CITATION]` in the query.",
        f"Share of queries with at least one statute-section key: {report.statute_share:.1%}.",
        "",
        (
            f"BM25 kept the {report.max_terms} terms with the highest IDF, because its p95 latency was"
            " over 1 second."
            if report.max_terms
            else "BM25 used every query term after stop words."
        ),
        "",
        "## May-leak check",
        "",
        "The masker drops clear leaks. A query can still hold a Gold party word that was too common"
        " for the drop rules. Example words are a place word and a whole common name. `mask` does not"
        " change for this check. The evaluation computes the flag when it runs.",
        "",
        flagged_note,
        "",
        "### Each metric on all cases and on the cases without the flag",
        "",
        'For hybrid plus reranker and plus graph expansion, "all" means their stable-hash sample.',
        "For the other configurations, it means every used case.",
        "",
        "| Configuration | recall@50 all | recall@50 without flag | nDCG@10 all |"
        " nDCG@10 without flag | MRR all | MRR without flag |",
        "|---|---|---|---|---|---|---|",
        *_may_leak_metric_rows(report, configs),
        "",
        "### Order of the configurations",
        "",
        "Every pair is compared on the stable-hash sample, where every configuration ran. A pair"
        " changes order when the two means change sides.",
        "",
        "| Metric | Same order on both sets? | Pairs whose order changes |",
        "|---|---|---|",
        *_order_rows(report, configs),
        "",
        "## Metrics",
        "",
        "Binary relevance. The 95% interval is a bootstrap over cases (1,000 resamples, fixed seed).",
        "",
        "| Configuration | recall@50 (95% interval) | nDCG@10 (95% interval) | MRR (95% interval) |",
        "|---|---|---|---|",
        *(_metrics_row(config, report) for config in configs),
        "",
        "### Paired gains on the sample",
        "",
        "The reranker gain is against hybrid. The expansion gain is against hybrid plus reranker.",
        "",
        "| Gain | recall@50 (95% interval) | nDCG@10 | MRR |",
        "|---|---|---|---|",
        *(_gains_rows(report)),
        "",
        "## Results by decade of the Citing Judgment",
        "",
        "Every decade is shown, with a headline number for 1990 on.",
        "",
        *_decade_section(report, configs),
        "",
        "## By decade of the Gold Judgment",
        "",
        "recall@50 over Gold Judgments, not cases.",
        "",
        *_gold_decade_table(report, configs),
        "",
        "## HNSW recall",
        "",
        f"HNSW recall against exact dense search, on the sample: {report.hnsw_recall:.1%}."
        " It is the mean share of an exact top-50 that HNSW also returns.",
        "",
        "## Latency (machine-dependent)",
        "",
        "This section is machine-dependent and is the only part of the report that is.",
        f"Device: {report.machine.get('device', 'unknown')}. CPU: {report.machine.get('cpu', 'unknown')}."
        f" Threads: {report.machine.get('threads', 'unknown')}. System load: {report.machine.get('load')}.",
        f"Measured on {report.latency_cases} cases, one at a time, after 10 warm-up cases.",
        "",
        "| Configuration | Stage | p50 (ms) | p95 (ms) |",
        "|---|---|---|---|",
        *(
            f"| {LABELS[config]} | {stage} | {p50 * 1000:.1f} | {p95 * 1000:.1f} |"
            for config, stages in report.latency.items()
            for stage, (p50, p95) in sorted(stages.items())
        ),
        "",
    ]
    if data_home is not None:
        lines += [
            "## Disk use",
            "",
            "The app's own files and large Postgres tables and indexes.",
            "",
            *disk_use_lines(disk_use(conn, data_home)),
            "",
        ]
    reports_dir.mkdir(parents=True, exist_ok=True)
    out = reports_dir / f"retrieval-{report.snapshot_id[:12]}.md"
    out.write_text("\n".join(lines))
    return out


def _span(first: dt.date | None, last: dt.date | None) -> str:
    return f"{first} to {last}" if first and last else "unknown"


def _per_case(report: RetrievalReport, config: str) -> dict[str, dict[str, float]]:
    return {cid: report.cases[cid].score(outcome.ranked) for cid, outcome in report.outcomes[config].items()}


def _case_scores(
    report: RetrievalReport, config: str, *, without_flag: bool = False, sample_only: bool = False
) -> dict[str, dict[str, float]]:
    sample = set(report.sample_ids) if sample_only else None
    return {
        cid: scores
        for cid, scores in _per_case(report, config).items()
        if (sample is None or cid in sample) and not (without_flag and report.cases[cid].may_leak)
    }


def _metric_values(report: RetrievalReport, config: str, metric: str, *, without_flag: bool) -> list[float]:
    return [scores[metric] for scores in _case_scores(report, config, without_flag=without_flag).values()]


def _mean_metric(
    report: RetrievalReport,
    config: str,
    metric: str,
    *,
    without_flag: bool,
    sample_only: bool = False,
) -> float | None:
    scores = _case_scores(report, config, without_flag=without_flag, sample_only=sample_only)
    values = [value[metric] for value in scores.values()]
    return _mean(values) if values else None


def _metric_cell(values: Sequence[float]) -> str:
    if not values:
        return "–"
    low, high = bootstrap_ci(values)
    return f"{_mean(values):.4f} ({low:.4f}–{high:.4f})"


def _may_leak_metric_rows(report: RetrievalReport, configs: Sequence[str]) -> list[str]:
    rows: list[str] = []
    for config in configs:
        cells = [LABELS[config]]
        for metric in METRICS:
            for without_flag in (False, True):
                cells.append(_metric_cell(_metric_values(report, config, metric, without_flag=without_flag)))
        rows.append("| " + " | ".join(cells) + " |")
    return rows


def _sign(value: float) -> int:
    return (value > 0) - (value < 0)


def _order_rows(report: RetrievalReport, configs: Sequence[str]) -> list[str]:
    rows: list[str] = []
    for metric in METRICS:
        all_scores = {
            c: _mean_metric(report, c, metric, without_flag=False, sample_only=True) for c in configs
        }
        without_scores = {
            c: _mean_metric(report, c, metric, without_flag=True, sample_only=True) for c in configs
        }
        changes: list[str] = []
        compared = 0
        for index, left in enumerate(configs):
            for right in configs[index + 1 :]:
                a, b = all_scores[left], all_scores[right]
                a2, b2 = without_scores[left], without_scores[right]
                if None in (a, b, a2, b2):
                    continue
                compared += 1
                if _sign(a - b) != _sign(a2 - b2):
                    changes.append(f"{LABELS[left]} and {LABELS[right]}")
        same = "not compared" if compared == 0 else ("no" if changes else "yes")
        rows.append(f"| {metric} | {same} | {', '.join(changes) if changes else '–'} |")
    return rows


def _mean(values: Sequence[float]) -> float:
    return statistics.fmean(values) if values else 0.0


def _metrics_row(config: str, report: RetrievalReport) -> str:
    per_case = _per_case(report, config)
    cells = [LABELS[config]]
    for metric in METRICS:
        values = [scores[metric] for scores in per_case.values()]
        low, high = bootstrap_ci(values)
        cells.append(f"{_mean(values):.4f} ({low:.4f}–{high:.4f})")
    return "| " + " | ".join(cells) + " |"


def _gains_rows(report: RetrievalReport) -> list[str]:
    rows: list[str] = []
    for label, new, old in (
        ("Reranker", "hybrid+rerank", "hybrid"),
        ("Graph expansion", "hybrid+rerank+expand", "hybrid+rerank"),
    ):
        if new not in report.outcomes or old not in report.outcomes:
            continue
        newer, older = _per_case(report, new), _per_case(report, old)
        shared = sorted(set(newer) & set(older))
        cells = [label]
        for metric in METRICS:
            wins = [newer[cid][metric] for cid in shared]
            losses = [older[cid][metric] for cid in shared]
            low, high = paired_bootstrap(wins, losses)
            cells.append(f"{_mean(wins) - _mean(losses):+.4f} ({low:+.4f}–{high:+.4f})")
        rows.append("| " + " | ".join(cells) + " |")
    return rows


def _decades(report: RetrievalReport) -> list[str]:
    return sorted({c.citing_decade for c in report.cases.values()})


def _decade_section(report: RetrievalReport, configs: Sequence[str]) -> list[str]:
    lines: list[str] = []
    for title, without_flag in (
        ("All cases", False),
        ("Cases without the may-leak flag", True),
    ):
        lines += [f"### {title}", ""]
        lines += _decade_tables(report, configs, without_flag=without_flag)
    return lines


def _decade_tables(
    report: RetrievalReport, configs: Sequence[str], *, without_flag: bool = False
) -> list[str]:
    decades = _decades(report)
    lines: list[str] = []
    for metric in METRICS:
        lines += [
            f"#### {metric}",
            "",
            "| Configuration | " + " | ".join([*decades, "1990 on"]) + " |",
            "|" + "---|" * (len(decades) + 2),
        ]
        for config in configs:
            per_case = _case_scores(report, config, without_flag=without_flag)
            cells = [LABELS[config]]
            for decade in decades:
                values = [
                    scores[metric]
                    for cid, scores in per_case.items()
                    if report.cases[cid].citing_decade == decade
                ]
                cells.append(f"{_mean(values):.4f}" if values else "–")
            values = [
                scores[metric]
                for cid, scores in per_case.items()
                if report.cases[cid].as_of_date.year >= 1990
            ]
            cells.append(f"{_mean(values):.4f}" if values else "–")
            lines.append("| " + " | ".join(cells) + " |")
        lines.append("")
    return lines


def _gold_decade_table(report: RetrievalReport, configs: Sequence[str]) -> list[str]:
    decades = sorted({d for d in report.gold_decades.values()})
    header = "| Configuration | " + " | ".join(decades) + " |"
    lines = [header, "|" + "---|" * (len(decades) + 1)]
    for config in configs:
        top = {cid: set(outcome.ranked[:50]) for cid, outcome in report.outcomes[config].items()}
        hits: dict[str, int] = defaultdict(int)
        totals: dict[str, int] = defaultdict(int)
        for cid, paths in ((cid, report.cases[cid].gold) for cid in top):
            for path in paths:
                decade = report.gold_decades.get(path)
                if decade:
                    totals[decade] += 1
                    hits[decade] += path in top[cid]
        cells = [LABELS[config]] + [f"{hits[d] / totals[d]:.4f}" if totals[d] else "–" for d in decades]
        lines.append("| " + " | ".join(cells) + " |")
    return lines
