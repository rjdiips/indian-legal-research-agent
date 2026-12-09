"""`legal-agent parsing-eval`: compare the existing text with a Docling re-parse (ticket 18).

For each parse, the command measures Citation extraction, Resolution, masking, and BM25 and hybrid
search against the same main index. Only the query side changes: the index keeps the existing text.
The report gives the numbers overall, by decade and by Text quality, the parse time per Judgment and
per page, and a recommendation.

The Docling-side Resolution is in memory, with the same methods as `cite` except the crosswalk,
which needs saved Citations. Shortcut: no crosswalk; add it if a real run shows a string or name gap.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import re
import statistics
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import psycopg

from indian_sc_judgments_mcp.citations.extract import (
    Citation,
    Parsed,
    name_key,
    parse_judgment,
)
from indian_sc_judgments_mcp.corpus.clean import clean_text
from indian_sc_judgments_mcp.corpus.parse import Paragraph, opinions, paragraphs
from legal_agent.eval.mask import case_id
from legal_agent.eval.masking import Dropped, Gold, mask
from legal_agent.eval.metrics import bootstrap_ci, recall_at_k
from legal_agent.eval.retrieval_eval import Case, Outcome, search_one
from legal_agent.parsing.docling_reparse import (
    Parser,
    ReparseReport,
    docling_text_path,
    parse_sample,
    read_parse,
    read_sample,
)

PARSES = ("existing", "docling")
LABELS = {"existing": "Existing text", "docling": "Docling"}
CONFIGS = {"bm25": "BM25", "hybrid": "Hybrid"}
_SCR = re.compile(r"^\[(\d{4})\]\s*(SUPP\.\s*)?(\d+)?\s*S\.C\.R\.\s*(\d+)")


@dataclass(frozen=True)
class Meta:
    path: str
    title: str | None
    petitioner: str | None
    respondent: str | None
    citation: str | None
    case_id: str | None
    nc_display: str | None
    decision_date: dt.date | None
    has_text: bool
    text_quality: str | None


@dataclass(frozen=True)
class JudgmentStats:
    path: str
    decade: str
    quality: str
    citations: int
    resolved: int


@dataclass
class ParseResult:
    label: str
    judgments: list[JudgmentStats] = field(default_factory=list)
    cases: list[Case] = field(default_factory=list)
    outcomes: dict[str, dict[str, Outcome]] = field(default_factory=dict)
    dropped: dict[str, int] = field(
        default_factory=lambda: {"leak_name": 0, "leak_citation": 0, "too_short": 0}
    )
    errors: dict[str, str] = field(default_factory=dict)

    @property
    def citations(self) -> int:
        return sum(j.citations for j in self.judgments)

    @property
    def resolved(self) -> int:
        return sum(j.resolved for j in self.judgments)

    @property
    def resolution_rate(self) -> float:
        return self.resolved / self.citations if self.citations else 0.0


@dataclass
class ParsingReport:
    snapshot_id: str
    sample: tuple[str, ...]
    existing: ParseResult
    docling: ParseResult
    reparse: ReparseReport
    parse_meta: dict[str, dict] = field(default_factory=dict)
    machine: dict[str, str] = field(default_factory=dict)


def parsing_eval(
    conn: psycopg.Connection,
    *,
    data_home: Path,
    dsn: str,
    embed: Callable[[str], Sequence[float]],
    parser: Parser,
    sample_path: Path,
    machine: dict[str, str] | None = None,
) -> ParsingReport:
    """Re-parse the fixed sample, then measure both parses on the same index."""
    return asyncio.run(
        _parsing_eval(
            conn,
            data_home=data_home,
            dsn=dsn,
            embed=embed,
            parser=parser,
            sample_path=sample_path,
            machine=machine or {},
        )
    )


async def _parsing_eval(
    conn: psycopg.Connection,
    *,
    data_home: Path,
    dsn: str,
    embed: Callable[[str], Sequence[float]],
    parser: Parser,
    sample_path: Path,
    machine: dict[str, str],
) -> ParsingReport:
    snapshot_id = _latest_snapshot(conn)
    sample = read_sample(sample_path)
    corpus = _Corpus(conn)
    years = [(path, corpus.years[path]) for path in sample if path in corpus.years]
    reparse = parse_sample(years, data_home=data_home, parser=parser)
    existing = await _existing(conn, corpus, snapshot_id, sample, dsn, embed)
    docling = await _docling(corpus, data_home, sample, dsn, embed)
    parse_meta = {
        path: meta for path in sample if (meta := read_parse(data_home, path)) is not None
    }
    return ParsingReport(snapshot_id, tuple(sample), existing, docling, reparse, parse_meta, machine)


async def _existing(
    conn: psycopg.Connection,
    corpus: _Corpus,
    snapshot_id: str,
    sample: Sequence[str],
    dsn: str,
    embed: Callable[[str], Sequence[float]],
) -> ParseResult:
    result = ParseResult("existing")
    counts = {
        path: (total, resolved)
        for path, total, resolved in conn.execute(
            "SELECT citing_path, count(*), count(cited_path) FROM citations"
            " WHERE citing_path = ANY(%s) GROUP BY citing_path",
            [list(sample)],
        )
    }
    for path in sample:
        meta = corpus.meta.get(path)
        if meta is None:
            continue
        total, resolved = counts.get(path, (0, 0))
        result.judgments.append(
            JudgmentStats(path, _decade(meta.decision_date), meta.text_quality or "unknown", total, resolved)
        )
    rows = conn.execute(
        "SELECT case_id, query, as_of_date, gold, text_quality FROM masked_cases"
        " WHERE snapshot_id = %s AND citing_path = ANY(%s) ORDER BY case_id",
        [snapshot_id, list(sample)],
    ).fetchall()
    result.cases = [
        Case(case_id_, query, as_of, tuple(gold), _decade(as_of), quality)
        for case_id_, query, as_of, gold, quality in rows
    ]
    await _search(result, dsn, embed)
    return result


async def _docling(
    corpus: _Corpus,
    data_home: Path,
    sample: Sequence[str],
    dsn: str,
    embed: Callable[[str], Sequence[float]],
) -> ParseResult:
    result = ParseResult("docling")
    for path in sample:
        meta = corpus.meta.get(path)
        if meta is None or meta.decision_date is None:
            continue
        try:
            text = docling_text_path(data_home, path).read_text(encoding="utf-8")
        except FileNotFoundError:
            result.errors[path] = "no Docling text; the re-parse failed"
            continue
        cleaned = clean_text(text, path=path).text
        paras = paragraphs(cleaned)
        parsed = parse_judgment(
            cleaned,
            opinions(cleaned, paras),
            paras,
            path=path,
            case_id=meta.case_id,
            title=meta.title,
        )
        resolved = corpus.resolve(parsed, path, meta.decision_date)
        result.judgments.append(
            JudgmentStats(
                path,
                _decade(meta.decision_date),
                meta.text_quality or "unknown",
                len(parsed.citations),
                sum(1 for value in resolved.values() if value),
            )
        )
        result.cases += _docling_cases(
            path, meta, cleaned, paras, parsed, resolved, corpus.meta, result.dropped
        )
    await _search(result, dsn, embed)
    return result


async def _search(
    result: ParseResult, dsn: str, embed: Callable[[str], Sequence[float]]
) -> None:
    result.outcomes = {config: {} for config in CONFIGS}
    for case in result.cases:
        for config in CONFIGS:
            found = await search_one(config, case.query, case.as_of_date, dsn, embed)
            result.outcomes[config][case.case_id] = Outcome(
                case.case_id, tuple(j.path for j in found.judgments), dict(found.timings)
            )


def _docling_cases(
    path: str,
    meta: Meta,
    cleaned: str,
    paras: list[Paragraph],
    parsed: Parsed,
    resolved: dict[int, str | None],
    corpus: dict[str, Meta],
    dropped: dict[str, int],
) -> list[Case]:
    by_place: dict[tuple[int, int], list[int]] = defaultdict(list)
    for index, citation in enumerate(parsed.citations):
        if citation.paragraph is not None:
            by_place[(citation.opinion, citation.paragraph)].append(index)
    cases: list[Case] = []
    for (opinion, number), indexes in sorted(by_place.items()):
        paragraph = next(
            (p for p in paras if p.opinion == opinion and p.number == number), None
        )
        if paragraph is None:
            continue
        gold: dict[str, tuple[list[str], list[str]]] = {}
        no_date = False
        for index in indexes:
            cited = resolved.get(index)
            if not cited or cited == path or cited not in corpus:
                continue
            target = corpus[cited]
            if not target.has_text:
                continue
            if meta.decision_date is None or target.decision_date is None:
                no_date = True
            elif target.decision_date >= meta.decision_date:
                continue
            else:
                gold[cited] = (
                    [n for n in (target.petitioner, target.respondent) if n],
                    [target.citation] if target.citation else [],
                )
        if no_date or not gold:
            continue
        spans = [
            (max(parsed.citations[i].start, paragraph.start) - paragraph.start,
             min(parsed.citations[i].end, paragraph.end) - paragraph.start)
            for i in indexes
            if parsed.citations[i].start < paragraph.end and parsed.citations[i].end > paragraph.start
        ]  # fmt: skip
        result = mask(
            paragraph.text,
            spans,
            Gold(
                names=tuple(n for names, _ in gold.values() for n in names),
                citations=tuple(c for _, citations in gold.values() for c in citations),
            ),
        )
        if isinstance(result, Dropped):
            dropped[result.reason] += 1
            continue
        cases.append(
            Case(
                case_id(path, opinion, number),
                result.query,
                meta.decision_date,
                tuple(sorted(gold)),
                _decade(meta.decision_date),
                meta.text_quality,
            )
        )
    return cases


class _Corpus:
    """Judgment metadata and the in-memory Resolution indexes."""

    def __init__(self, conn: psycopg.Connection) -> None:
        rows = conn.execute(
            "SELECT path, reporter_year, title, petitioner, respondent, citation, case_id, nc_display,"
            " decision_date, clean_text_sha256 IS NOT NULL, text_quality FROM judgments"
        ).fetchall()
        self.meta: dict[str, Meta] = {}
        self.years: dict[str, int] = {}
        self.scr_full: dict[tuple[int, int, int], list[tuple[bool, str]]] = defaultdict(list)
        self.scr_year_page: dict[tuple[int, int], list[tuple[bool, str]]] = defaultdict(list)
        self.insc: dict[str, set[str]] = defaultdict(set)
        self.titles: dict[str, list[tuple[str, dt.date | None]]] = defaultdict(list)
        for row in rows:
            meta = Meta(row[0], *row[2:11])
            self.meta[meta.path] = meta
            self.years[meta.path] = row[1]
            if meta.citation and (match := _SCR.match(meta.citation)):
                year, supp = int(match[1]), bool(match[2])
                volume = int(match[3]) if match[3] else None
                page = int(match[4])
                self.scr_year_page[(year, page)].append((supp, meta.path))
                if volume is not None:
                    self.scr_full[(year, volume, page)].append((supp, meta.path))
            for key in (meta.case_id, meta.nc_display):
                if key:
                    self.insc[_normal(key)].add(meta.path)
            text = (
                f"{meta.petitioner} v. {meta.respondent}"
                if meta.petitioner and meta.respondent
                else meta.title or ""
            )
            if key := name_key(text):
                self.titles[key].append((meta.path, meta.decision_date))

    def resolve(self, parsed: Parsed, citing: str, as_of: dt.date) -> dict[int, str | None]:
        resolved: dict[int, str | None] = {}
        method: dict[int, str] = {}
        for index, citation in enumerate(parsed.citations):
            paths = self._string(citation, citing)
            if len(paths) == 1:
                resolved[index], method[index] = next(iter(paths)), "string"
        groups: dict[tuple[int, int | None], list[int]] = defaultdict(list)
        for index, citation in enumerate(parsed.citations):
            groups[(citation.opinion, citation.group)].append(index)
        for indexes in groups.values():
            found = {resolved[i] for i in indexes if method.get(i) == "string" and resolved.get(i)}
            if len(found) == 1:
                for i in indexes:
                    if i not in resolved:
                        resolved[i], method[i] = next(iter(found)), "parallel"
        for index, citation in enumerate(parsed.citations):
            if index in resolved:
                continue
            key = name_key(citation.case_name or "")
            if not key:
                continue
            paths = {
                p
                for p, decided in self.titles.get(key, [])
                if p != citing and decided is not None and decided <= as_of
            }
            if len(paths) == 1:
                resolved[index], method[index] = next(iter(paths)), "name"
        for index, citation in enumerate(parsed.citations):
            if index not in resolved and citation.refers_to is not None:
                resolved[index] = resolved.get(citation.refers_to)
        return resolved

    def _string(self, citation: Citation, citing: str) -> set[str]:
        if citation.reporter == "INSC":
            return self.insc.get(_normal(citation.canon or ""), set()) - {citing}
        if citation.reporter != "SCR" or citation.year is None or citation.page is None:
            return set()
        if citation.volume is not None:
            rows = self.scr_full.get((citation.year, citation.volume, citation.page), [])
        else:
            rows = self.scr_year_page.get((citation.year, citation.page), [])
        tiers = [
            (1 if supp == citation.supp else 2, path)
            for supp, path in rows
            if citation.supp or supp == citation.supp
        ]
        if not tiers:
            return set()
        best = min(tier for tier, _ in tiers)
        return {path for tier, path in tiers if tier == best} - {citing}


def _normal(value: str) -> str:
    return value.upper().replace(" ", "")


def _decade(date: dt.date | None) -> str:
    return f"{(date.year // 10) * 10}s" if date else "no date"


def _latest_snapshot(conn: psycopg.Connection) -> str:
    row = conn.execute("SELECT snapshot_id FROM snapshots ORDER BY fetched_at DESC LIMIT 1").fetchone()
    if row is None:
        raise LookupError("no Snapshot yet; run ingest")
    return row[0]


def _recall(cases: Sequence[Case], outcomes: dict[str, Outcome], config: str) -> list[float]:
    return [
        recall_at_k(outcomes[case.case_id].ranked, set(case.gold), 50)
        for case in cases
        if case.case_id in outcomes
    ]


def _mean(values: Sequence[float]) -> float:
    return statistics.fmean(values) if values else 0.0


def _row(label: str, parse: ParseResult) -> str:
    cells = [
        label,
        str(parse.citations),
        f"{parse.resolution_rate:.1%}",
        str(len(parse.cases)),
    ]
    for config in CONFIGS:
        values = _recall(parse.cases, parse.outcomes[config], config)
        low, high = bootstrap_ci(values)
        cells.append(f"{_mean(values):.4f} ({low:.4f}–{high:.4f})" if values else "–")
    return "| " + " | ".join(cells) + " |"


def write_parsing_report(
    conn: psycopg.Connection, report: ParsingReport, reports_dir: Path
) -> Path:
    """`reports/parsing-<snapshot_id[:12]>.md`."""
    existing, docling = report.existing, report.docling
    lines = [
        f"# Parsing comparison: Snapshot `{report.snapshot_id}`",
        "",
        f"Sample: {len(report.sample)} Citing Judgments that have Masked cases, stratified by decade"
        " and Text quality and chosen by stable hash. It is the committed fixed list.",
        "",
        "The limit: only the query side changes. Both parses search the same main index, which holds"
        " the existing text and its vectors. A Docling parse changes the query and its Gold set,"
        " not the index.",
        "",
        "## Overall",
        "",
        "| Parse | Citation count | Resolution rate | Masked cases | recall@50 BM25 (95% interval)"
        " | recall@50 hybrid (95% interval) |",
        "|---|---|---|---|---|---|",
        _row(LABELS["existing"], existing),
        _row(LABELS["docling"], docling),
        "",
        f"Cases dropped after masking: existing {existing.dropped}; Docling {docling.dropped}.",
        "",
        "## By decade of the Citing Judgment",
        "",
        "| Parse | Decade | Judgments | Citation count | Resolution rate | Masked cases"
        " | recall@50 BM25 | recall@50 hybrid |",
        "|---|---|---|---|---|---|---|---|",
        *_groups(existing, docling, key="decade"),
        "",
        "## By Text quality of the Citing Judgment",
        "",
        "| Parse | Text quality | Judgments | Citation count | Resolution rate | Masked cases"
        " | recall@50 BM25 | recall@50 hybrid |",
        "|---|---|---|---|---|---|---|---|",
        *_groups(existing, docling, key="quality"),
        "",
        "## Parse time",
        "",
        f"Docling parsed {report.reparse.parsed} Judgment(s), skipped {report.reparse.skipped} from an"
        f" earlier run of the same version, and failed on {len(report.reparse.errors)}."
        f" Wall time {report.reparse.seconds:.1f} s.",
        "",
    ]
    times = [
        meta for path in report.sample if (meta := report.parse_meta.get(path)) is not None
    ]
    if times:
        seconds = sorted(float(meta["seconds"]) for meta in times)
        per_page = sorted(float(meta["seconds_per_page"]) for meta in times)
        lines += [
            "| Per Judgment or page | Median | 95th percentile |",
            "|---|---|---|",
            f"| Parse time per Judgment (s) | {statistics.median(seconds):.2f} |"
            f" {_percentile(seconds, 0.95):.2f} |",
            f"| Parse time per page (s) | {statistics.median(per_page):.2f} |"
            f" {_percentile(per_page, 0.95):.2f} |",
            "",
            "| Judgment | Pages | Seconds | Seconds per page |",
            "|---|---|---|---|",
            *(
                f"| `{meta['path']}` | {meta['pages']} | {meta['seconds']} |"
                f" {meta['seconds_per_page']} |"
                for meta in times
            ),
            "",
        ]
    lines += [
        "## Recommendation",
        "",
        recommendation(report),
        "",
    ]
    reports_dir.mkdir(parents=True, exist_ok=True)
    out = reports_dir / f"parsing-{report.snapshot_id[:12]}.md"
    out.write_text("\n".join(lines))
    return out


def _percentile(values: Sequence[float], q: float) -> float:
    return values[min(len(values) - 1, int(q * len(values)))] if values else 0.0


def _groups(existing: ParseResult, docling: ParseResult, *, key: str) -> list[str]:
    rows: list[str] = []
    for parse in (existing, docling):
        groups: dict[str, list[JudgmentStats]] = defaultdict(list)
        for judgment in parse.judgments:
            groups[getattr(judgment, key)].append(judgment)
        for group in sorted(groups):
            stats = groups[group]
            citations = sum(j.citations for j in stats)
            resolved = sum(j.resolved for j in stats)
            cases = [c for c in parse.cases if _group_of(c, key) == group]
            cells = [
                LABELS[parse.label],
                group,
                str(len(stats)),
                str(citations),
                f"{resolved / citations:.1%}" if citations else "–",
                str(len(cases)),
            ]
            for config in CONFIGS:
                values = _recall(cases, parse.outcomes[config], config)
                cells.append(f"{_mean(values):.4f}" if values else "–")
            rows.append("| " + " | ".join(cells) + " |")
    return rows


def _group_of(case: Case, key: str) -> str:
    return case.citing_decade if key == "decade" else (case.text_quality or "unknown")


def recommendation(report: ParsingReport) -> str:
    existing = _mean(_recall(report.existing.cases, report.existing.outcomes["hybrid"], "hybrid"))
    docling = _mean(_recall(report.docling.cases, report.docling.outcomes["hybrid"], "hybrid"))
    gain = docling - existing
    if not report.docling.cases:
        verdict = "Keep the existing text: the Docling parse gave no Masked case."
    elif gain >= 0.02:
        verdict = "Re-parse the whole corpus: Docling recall@50 is at least 2 points higher."
    elif gain > 0:
        verdict = "Re-parse only a slice: Docling recall@50 is higher, but by less than 2 points."
    else:
        verdict = "Keep the existing text: Docling recall@50 is not higher."
    return (
        f"{verdict} Hybrid recall@50: existing {existing:.4f}, Docling {docling:.4f},"
        f" difference {gain:+.4f}. Existing Resolution rate {report.existing.resolution_rate:.1%},"
        f" Docling {report.docling.resolution_rate:.1%}."
    )
