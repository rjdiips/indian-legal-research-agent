"""`legal-agent parsing-eval`: compare the existing text with up to three Docling parses (ticket 18).

The command parses the fixed sample with each selected parser, then measures, for every parse, the
share of word tokens outside the fixed word list, Citation extraction, Resolution, masking and BM25
recall@50 against the same main index. Only the query side changes: the index keeps the existing
text. Hybrid search is left out, because the older Gold Judgments have no vectors until the full
`embed` run, which waits for this result.

The text-layer and fresh-OCR parses run on all 200 sample Judgments. The vision-model parse runs on
40 `ocr` Judgments, after a 5-page timing probe. The report gives the main tables, the paired
differences on the 40, the parse times and the recommendation.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import re
import statistics
from collections import defaultdict
from collections.abc import Mapping, Sequence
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
from indian_sc_judgments_mcp.corpus.structure import clean_text_path
from indian_sc_judgments_mcp.search import terms
from indian_sc_judgments_mcp.search.chunk import chunk_judgment
from legal_agent.db.corpus import snapshot_manifest
from legal_agent.eval.mask import case_id, window_case_id
from legal_agent.eval.masking import (
    Dropped,
    Gold,
    distinctive_words,
    judgment_start,
    mask,
    near_marker_words,
)
from legal_agent.eval.metrics import bootstrap_ci, paired_bootstrap, recall_at_k
from legal_agent.eval.retrieval_eval import Case, Outcome, search_one
from legal_agent.parsing.docling_reparse import (
    DOCLING_OCR,
    DOCLING_TEXT_LAYER,
    DOCLING_VLM,
    DOCLING_VLM_2B,
    Parser,
    ReparseReport,
    parse_sample,
    parse_text_path,
    read_parse,
    read_sample,
    read_vlm_sample,
)
from legal_agent.parsing.text_quality import load_lexicon, unknown_token_share

SCANS = 31_432  # Judgments whose text_quality is `ocr` on 2026-12-09
PROBE_PAGES = 5

LABELS = {
    "existing": "Existing text",
    DOCLING_TEXT_LAYER: "Docling, text layer",
    DOCLING_OCR: "Docling, fresh OCR (Tesseract)",
    DOCLING_VLM: "Docling VLM, Granite Docling V2 500M",
    DOCLING_VLM_2B: "Docling VLM, Granite Docling V2 2B",
}
MAIN_PARSES = ("existing", DOCLING_TEXT_LAYER, DOCLING_OCR)
VLM_PARSES = (DOCLING_VLM, DOCLING_VLM_2B)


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
    text_quality_class: str  # the Text quality classification (`ocr` or `born_digital`)
    unknown_share: float  # the unknown-token share: tokens outside the word list
    citations: int
    resolved: int


@dataclass
class ParseResult:
    name: str
    judgments: list[JudgmentStats] = field(default_factory=list)
    cases: list[Case] = field(default_factory=list)
    outcomes: dict[str, Outcome] = field(default_factory=dict)
    dropped: dict[str, int] = field(
        default_factory=lambda: {"leak_name": 0, "leak_citation": 0, "too_short": 0}
    )
    errors: dict[str, str] = field(default_factory=dict)
    device: str = "cpu"
    settings: dict = field(default_factory=dict)
    excluded_cited_not_earlier: int = 0
    case_paths: dict[str, str] = field(default_factory=dict)

    @property
    def label(self) -> str:
        return LABELS.get(self.name, self.name)

    @property
    def citations(self) -> int:
        return sum(j.citations for j in self.judgments)

    @property
    def resolved(self) -> int:
        return sum(j.resolved for j in self.judgments)

    @property
    def resolution_rate(self) -> float:
        return self.resolved / self.citations if self.citations else 0.0

    @property
    def unknown_share(self) -> float:
        return _mean([j.unknown_share for j in self.judgments])

    @property
    def paths(self) -> set[str]:
        return {j.path for j in self.judgments}


@dataclass(frozen=True)
class Probe:
    parser: str
    pages: int
    seconds: float
    device: str

    @property
    def seconds_per_page(self) -> float:
        return self.seconds / self.pages if self.pages else 0.0


@dataclass
class ParsingReport:
    snapshot_id: str
    sample: tuple[str, ...]
    vlm_sample: tuple[str, ...]
    parses: dict[str, ParseResult]
    reparse: dict[str, ReparseReport]
    skipped: dict[str, str] = field(default_factory=dict)
    probe: Probe | None = None
    parse_meta: dict[tuple[str, str], dict] = field(default_factory=dict)


def parsing_eval(
    conn: psycopg.Connection,
    *,
    data_home: Path,
    dsn: str,
    parsers: Sequence[Parser],
    sample_path: Path,
    vlm_sample_path: Path,
    skipped: Mapping[str, str] | None = None,
    probe_pages: int = PROBE_PAGES,
) -> ParsingReport:
    """Parse the fixed sample with each parser, then measure every parse on the main index."""
    return asyncio.run(
        _parsing_eval(
            conn,
            data_home=data_home,
            dsn=dsn,
            parsers=parsers,
            sample_path=sample_path,
            vlm_sample_path=vlm_sample_path,
            skipped=skipped or {},
            probe_pages=probe_pages,
        )
    )


async def _parsing_eval(
    conn: psycopg.Connection,
    *,
    data_home: Path,
    dsn: str,
    parsers: Sequence[Parser],
    sample_path: Path,
    vlm_sample_path: Path,
    skipped: Mapping[str, str],
    probe_pages: int,
) -> ParsingReport:
    snapshot_id = snapshot_manifest(conn)["snapshot_id"]
    sample = read_sample(sample_path)
    vlm_sample = read_vlm_sample(vlm_sample_path)
    corpus = _Corpus(conn)
    frequencies = terms.all_document_frequencies(conn)
    lexicon = load_lexicon()

    parses: dict[str, ParseResult] = {
        "existing": await _measure_existing(conn, corpus, snapshot_id, sample, data_home, dsn, lexicon)
    }
    reparse: dict[str, ReparseReport] = {}
    notes = dict(skipped)
    probe: Probe | None = None

    for parser in parsers:
        if parser.name in VLM_PARSES:
            continue
        paths = _paths_for(parser, sample, vlm_sample)
        reparse[parser.name] = parse_sample(_targets(paths, corpus), data_home=data_home, parser=parser)
        parses[parser.name] = await _measure_docling(
            parser, paths, data_home, corpus, frequencies, dsn, lexicon
        )

    for parser in parsers:
        if parser.name not in VLM_PARSES:
            continue
        if parser.name == DOCLING_VLM and probe is None and vlm_sample:
            probe = _probe(parser, vlm_sample, corpus, data_home, probe_pages)
        paths = _paths_for(parser, sample, vlm_sample)
        reparse[parser.name] = parse_sample(_targets(paths, corpus), data_home=data_home, parser=parser)
        parses[parser.name] = await _measure_docling(
            parser, paths, data_home, corpus, frequencies, dsn, lexicon
        )

    parse_meta = {
        (parser.name, path): meta
        for parser in parsers
        for path in _paths_for(parser, sample, vlm_sample)
        if (meta := read_parse(data_home, parser.cache_key, path)) is not None
    }
    return ParsingReport(
        snapshot_id,
        tuple(sample),
        tuple(vlm_sample),
        parses,
        reparse,
        notes,
        probe,
        parse_meta,
    )


def _paths_for(parser: Parser, sample: Sequence[str], vlm_sample: Sequence[str]) -> Sequence[str]:
    return vlm_sample if parser.name in VLM_PARSES else sample


def _targets(paths: Sequence[str], corpus: _Corpus) -> list[tuple[str, int]]:
    return [(path, corpus.years[path]) for path in paths if path in corpus.years]


def _probe(
    parser: Parser,
    vlm_sample: Sequence[str],
    corpus: _Corpus,
    data_home: Path,
    pages: int,
) -> Probe | None:
    first = next((path for path in vlm_sample if path in corpus.years), None)
    if first is None:
        return None
    run = parse_sample(
        [(first, corpus.years[first])],
        data_home=data_home,
        parser=parser,
        page_range=(1, pages),
        save=False,
    )
    measured = run.pages or pages
    return Probe(parser.name, measured, run.seconds, run.device)


async def _measure_existing(
    conn: psycopg.Connection,
    corpus: _Corpus,
    snapshot_id: str,
    sample: Sequence[str],
    data_home: Path,
    dsn: str,
    lexicon: frozenset[str],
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
        if meta is None or meta.decision_date is None:
            continue
        try:
            text = clean_text_path(data_home, path).read_text(encoding="utf-8")
        except FileNotFoundError:
            result.errors[path] = "no cleaned text"
            continue
        total, resolved = counts.get(path, (0, 0))
        result.judgments.append(
            JudgmentStats(
                path,
                _decade(meta.decision_date),
                meta.text_quality or "unknown",
                unknown_token_share(text, lexicon),
                total,
                resolved,
            )
        )
    rows = conn.execute(
        "SELECT case_id, query, as_of_date, gold, text_quality, citing_path FROM masked_cases"
        " WHERE snapshot_id = %s AND citing_path = ANY(%s) ORDER BY case_id",
        [snapshot_id, list(sample)],
    ).fetchall()
    result.cases = [
        Case(case_id_, query, as_of, tuple(gold), _decade(as_of), quality)
        for case_id_, query, as_of, gold, quality, _citing in rows
    ]
    result.case_paths = {row[0]: row[5] for row in rows}
    await _search(result, dsn)
    return result


async def _measure_docling(
    parser: Parser,
    paths: Sequence[str],
    data_home: Path,
    corpus: _Corpus,
    frequencies: dict[str, int],
    dsn: str,
    lexicon: frozenset[str],
) -> ParseResult:
    result = ParseResult(
        parser.name,
        device=getattr(parser, "device", "cpu"),
        settings=dict(parser.settings),
    )
    for path in paths:
        meta = corpus.meta.get(path)
        if meta is None or meta.decision_date is None:
            continue
        try:
            text = parse_text_path(data_home, parser.cache_key, path).read_text(encoding="utf-8")
        except FileNotFoundError:
            result.errors[path] = "no parsed text; the parse failed"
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
                unknown_token_share(cleaned, lexicon),
                len(parsed.citations),
                sum(1 for value in resolved.values() if value),
            )
        )
        result.cases += _cases(path, meta, cleaned, paras, parsed, resolved, corpus.meta, frequencies, result)
    await _search(result, dsn)
    return result


async def _search(result: ParseResult, dsn: str) -> None:
    for case in result.cases:
        found = await search_one(
            "bm25", case.query, case.as_of_date, dsn, lambda _query: [], embedded_only=False
        )
        result.outcomes[case.case_id] = Outcome(
            case.case_id, tuple(j.path for j in found.judgments), dict(found.timings)
        )


def _cases(
    path: str,
    meta: Meta,
    cleaned: str,
    paras: list[Paragraph],
    parsed: Parsed,
    resolved: dict[int, str | None],
    corpus: dict[str, Meta],
    frequencies: dict[str, int],
    result: ParseResult,
) -> list[Case]:
    """The numbered-paragraph cases of a parse, or its body-window cases when it has none."""
    if any(p.number is not None for p in paras):
        return _paragraph_cases(path, meta, paras, parsed, resolved, corpus, frequencies, result)
    return _window_cases(path, meta, cleaned, paras, parsed, resolved, corpus, frequencies, result)


def _paragraph_cases(
    path: str,
    meta: Meta,
    paras: list[Paragraph],
    parsed: Parsed,
    resolved: dict[int, str | None],
    corpus: dict[str, Meta],
    frequencies: dict[str, int],
    result: ParseResult,
) -> list[Case]:
    places = sorted(
        {
            (citation.opinion, citation.paragraph)
            for citation in parsed.citations
            if citation.paragraph is not None
        }
    )
    cases: list[Case] = []
    for opinion, number in places:
        paragraph = next((p for p in paras if p.opinion == opinion and p.number == number), None)
        if paragraph is None:
            continue
        indexes = [
            i
            for i, citation in enumerate(parsed.citations)
            if citation.start < paragraph.end and citation.end > paragraph.start
        ]
        cases.extend(
            _one_case(
                path,
                meta,
                paragraph.text,
                paragraph.start,
                indexes,
                parsed,
                resolved,
                corpus,
                frequencies,
                result,
                case_id(path, opinion, number),
            )
        )
    return cases


def _window_cases(
    path: str,
    meta: Meta,
    cleaned: str,
    paras: list[Paragraph],
    parsed: Parsed,
    resolved: dict[int, str | None],
    corpus: dict[str, Meta],
    frequencies: dict[str, int],
    result: ParseResult,
) -> list[Case]:
    start_offset = judgment_start(cleaned)
    cases: list[Case] = []
    for chunk in chunk_judgment(cleaned, paras):
        if chunk.paragraph is not None or chunk.section != "body":
            continue
        if start_offset is not None and chunk.start < start_offset:
            continue
        indexes = [
            i for i, citation in enumerate(parsed.citations) if chunk.start <= citation.start < chunk.end
        ]
        overlapping = [
            i
            for i, citation in enumerate(parsed.citations)
            if citation.start < chunk.end and citation.end > chunk.start
        ]
        cases.extend(
            _one_case(
                path,
                meta,
                chunk.text,
                chunk.start,
                indexes,
                parsed,
                resolved,
                corpus,
                frequencies,
                result,
                window_case_id(path, chunk.opinion, chunk.start),
                mask_indexes=overlapping,
            )
        )
    return cases


def _one_case(
    path: str,
    meta: Meta,
    text: str,
    start: int,
    indexes: Sequence[int],
    parsed: Parsed,
    resolved: dict[int, str | None],
    corpus: dict[str, Meta],
    frequencies: dict[str, int],
    result: ParseResult,
    key: str,
    *,
    mask_indexes: Sequence[int] | None = None,
) -> list[Case]:
    gold = _gold(path, meta, indexes, resolved, corpus, result)
    if not gold:
        return []
    names = tuple(n for g in gold.values() for n in g["names"])
    spans = [
        (
            max(parsed.citations[i].start, start) - start,
            min(parsed.citations[i].end, start + len(text)) - start,
        )
        for i in (mask_indexes if mask_indexes is not None else indexes)
        if parsed.citations[i].start < start + len(text) and parsed.citations[i].end > start
    ]
    masked = mask(
        text,
        spans,
        Gold(
            names=names,
            citations=tuple(c for g in gold.values() for c in g["citations"]),
            distinctive=distinctive_words(names, frequencies),
            near_marker=near_marker_words(names, frequencies),
        ),
    )
    if isinstance(masked, Dropped):
        result.dropped[masked.reason] += 1
        return []
    result.case_paths[key] = path
    return [
        Case(
            key,
            masked.query,
            meta.decision_date,
            tuple(sorted(gold)),
            _decade(meta.decision_date),
            meta.text_quality,
        )
    ]


def _gold(
    path: str,
    meta: Meta,
    indexes: Sequence[int],
    resolved: dict[int, str | None],
    corpus: dict[str, Meta],
    result: ParseResult,
) -> dict[str, dict]:
    gold: dict[str, dict] = {}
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
            result.excluded_cited_not_earlier += 1
        else:
            gold[cited] = {
                "names": [n for n in (target.petitioner, target.respondent) if n],
                "citations": [target.citation] if target.citation else [],
            }
    return {} if no_date else gold


class _Corpus:
    """Judgment metadata and the in-memory Resolution indexes, as in `parsing_eval` before."""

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


_SCR = re.compile(r"^\[(\d{4})\]\s*(SUPP\.\s*)?(\d+)?\s*S\.C\.R\.\s*(\d+)")


def _normal(value: str) -> str:
    return value.upper().replace(" ", "")


def _decade(date: dt.date | None) -> str:
    return f"{(date.year // 10) * 10}s" if date else "no date"


def _mean(values: Sequence[float]) -> float:
    return statistics.fmean(values) if values else 0.0


def _recall(cases: Sequence[Case], outcomes: dict[str, Outcome]) -> list[float]:
    return [
        recall_at_k(outcomes[case.case_id].ranked, set(case.gold), 50)
        for case in cases
        if case.case_id in outcomes
    ]


def _metric_cell(values: Sequence[float]) -> str:
    if not values:
        return "–"
    low, high = bootstrap_ci(values)
    return f"{_mean(values):.4f} ({low:.4f}–{high:.4f})"


def _main_parses(report: ParsingReport) -> list[ParseResult]:
    return [report.parses[name] for name in MAIN_PARSES if name in report.parses]


def _vlm_parses(report: ParsingReport) -> list[ParseResult]:
    return [report.parses[name] for name in VLM_PARSES if name in report.parses]


def write_parsing_report(conn: psycopg.Connection, report: ParsingReport, reports_dir: Path) -> Path:
    """`reports/parsing-<snapshot_id[:12]>.md`. No timestamps: two runs give the same file."""
    lines = [
        f"# Parsing comparison: Snapshot `{report.snapshot_id}`",
        "",
        f"Sample: {len(report.sample)} Citing Judgments that have Masked cases, stratified by decade"
        " and Text quality, chosen by stable hash. It is the committed fixed list and at least 150 are"
        " `ocr`.",
        "",
        "The limit: only the query side changes. Every parse searches the same main index, which holds"
        " the existing text and its vectors. A Docling parse changes the query and its Gold set, not"
        " the index, so a gain measured here is a lower bound.",
        "",
        "Resolution on a Docling parse is in memory: it uses the string, parallel, name and link"
        " methods but leaves out the crosswalk, which needs saved Citations. Compare it across"
        " parses, not against the existing text.",
        "",
        "The *unknown-token share* is the share of word tokens of 3+ letters that are not in the fixed"
        " English and legal word list. Lower is better. Text quality (the `ocr` or `born_digital`"
        " classification) is a separate column. BM25 is the only configuration: the older Gold"
        " Judgments have no vectors until the full `embed` run, which waits for this result.",
        "",
        "## Docling and its settings",
        "",
        f"Docling version: {_docling_versions(report)}. Tesseract:"
        f" {_tesseract_versions(report)} at `/usr/bin/tesseract`.",
        "",
        "| Parse | Model or engine | OCR mode | Device | Threads |",
        "|---|---|---|---|---|",
        *(_settings_row(parse) for parse in [*_main_parses(report)[1:], *_vlm_parses(report)]),
        "",
        "Settings: "
        + "; ".join(_settings_detail(parse) for parse in [*_main_parses(report)[1:], *_vlm_parses(report)])
        + ".",
        "",
    ]
    if report.skipped:
        skipped = "; ".join(f"`{name}` ({reason})" for name, reason in sorted(report.skipped.items()))
        lines += [
            f"Skipped: {skipped}.",
            "",
        ]
    lines += [
        "## Overall",
        "",
        "| Parse | Unknown-token share | Citation count | Resolution rate | Masked cases |"
        " recall@50 BM25 (95% interval) |",
        "|---|---|---|---|---|---|",
        *(_overall_row(parse) for parse in _main_parses(report)),
        "",
        "Cases dropped after masking: "
        + "; ".join(
            f"{parse.label} {parse.dropped}" for parse in _main_parses(report) if parse.name != "existing"
        )
        + ". The existing text uses the stored Masked cases; its dropped cases are not recounted"
        " here.",
        "",
        "## By decade of the Citing Judgment",
        "",
        "| Parse | Decade | Judgments | Unknown-token share | Citation count | Resolution rate |"
        " Masked cases | recall@50 BM25 (95% interval) |",
        "|---|---|---|---|---|---|---|---|",
        *_groups(_main_parses(report), key="decade"),
        "",
        "## By Text quality of the Citing Judgment",
        "",
        "| Parse | Text quality | Judgments | Unknown-token share | Citation count |"
        " Resolution rate | Masked cases | recall@50 BM25 (95% interval) |",
        "|---|---|---|---|---|---|---|---|",
        *_groups(_main_parses(report), key="text_quality_class"),
        "",
        "## Parse time",
        "",
        *_time_section(report),
        "",
        "## Vision model on the 40-Judgment subset",
        "",
        f"The subset is {len(report.vlm_sample)} `ocr` Judgments from the sample, stratified by decade"
        f" and chosen by stable hash. It is the committed fixed list. {len(report.vlm_sample)} is too"
        " few for a reliable recall@50, so recall is a note, not the decision.",
        "",
        "| Parse | Judgments | Unknown-token share | Citation count | Resolution rate | Masked cases |"
        " recall@50 (note) |",
        "|---|---|---|---|---|---|---|",
        *(_subset_row(report, parse) for parse in [*_main_parses(report), *_vlm_parses(report)]),
        "",
    ]
    if len(_main_parses(report)) > 1:
        lines += [
            "### Paired per-Judgment differences",
            "",
            "Each value is the mean per-Judgment difference (other minus baseline), with a paired"
            " bootstrap 95% interval. A negative unknown-token share difference is better.",
            "",
            "| Comparison | Judgments | Unknown-token share | Citation count | Resolution rate |",
            "|---|---|---|---|---|",
            *_paired_rows(report),
            "",
        ]
    if not _vlm_parses(report):
        lines += [
            "The vision-model parse did not run on this machine: the GPU never had enough free"
            " memory (the vLLM server holds about 23 GB), and on the CPU one page did not finish in"
            " 16 minutes at the 2,048-token cap, so the 40-Judgment subset would take days.",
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


def _docling_versions(report: ParsingReport) -> str:
    versions = {
        str(parse.settings.get("docling_version"))
        for parse in [*_main_parses(report)[1:], *_vlm_parses(report)]
        if parse.settings.get("docling_version")
    }
    return ", ".join(sorted(versions)) if versions else "unknown"


def _tesseract_versions(report: ParsingReport) -> str:
    versions = {
        str(parse.settings.get("tesseract_version"))
        for parse in [*_main_parses(report)[1:], *_vlm_parses(report)]
        if parse.settings.get("tesseract_version")
    }
    return ", ".join(sorted(versions)) if versions else "not used"


def _settings_row(parse: ParseResult) -> str:
    settings = parse.settings
    engine = settings.get("model_id") or settings.get("ocr_engine") or "default"
    mode = settings.get("ocr_mode", "–")
    return f"| {parse.label} | `{engine}` | {mode} | {parse.device} | {settings.get('threads', '–')} |"


def _settings_detail(parse: ParseResult) -> str:
    settings = parse.settings
    return (
        f"`{parse.label}` do_ocr={settings.get('do_ocr')},"
        f" do_table_structure={settings.get('do_table_structure')},"
        f" force_full_page_ocr={settings.get('force_full_page_ocr')},"
        f" lang={settings.get('lang', [])}"
    )


def _overall_row(parse: ParseResult) -> str:
    values = _recall(parse.cases, parse.outcomes)
    cells = [
        parse.label,
        f"{parse.unknown_share:.4f}",
        str(parse.citations),
        f"{parse.resolution_rate:.1%}",
        str(len(parse.cases)),
        _metric_cell(values),
    ]
    return "| " + " | ".join(cells) + " |"


def _groups(parses: Sequence[ParseResult], *, key: str) -> list[str]:
    rows: list[str] = []
    for parse in parses:
        groups: dict[str, list[JudgmentStats]] = defaultdict(list)
        for judgment in parse.judgments:
            groups[getattr(judgment, key)].append(judgment)
        group_of = {j.path: getattr(j, key) for j in parse.judgments}
        for group in sorted(groups):
            stats = groups[group]
            citations = sum(j.citations for j in stats)
            resolved = sum(j.resolved for j in stats)
            cases = [c for c in parse.cases if group_of.get(parse.case_paths.get(c.case_id)) == group]
            cells = [
                parse.label,
                group,
                str(len(stats)),
                f"{_mean([j.unknown_share for j in stats]):.4f}",
                str(citations),
                f"{resolved / citations:.1%}" if citations else "–",
                str(len(cases)),
                _metric_cell(_recall(cases, parse.outcomes)),
            ]
            rows.append("| " + " | ".join(cells) + " |")
    return rows


def _time_section(report: ParsingReport) -> list[str]:
    lines = [
        "| Parse | Judgments | Pages | Median s/Judgment | p95 s/Judgment | Median s/page |"
        " p95 s/page | Device |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for parse in [*_main_parses(report)[1:], *_vlm_parses(report)]:
        metas = _metas(report, parse.name)
        if not metas:
            continue
        per_judgment = [float(meta["seconds"]) for meta in metas]
        per_page = [float(meta["seconds_per_page"]) for meta in metas]
        pages = sum(int(meta["pages"]) for meta in metas)
        device = metas[-1].get("device", parse.device)
        lines.append(
            f"| {parse.label} | {len(metas)} | {pages} |"
            f" {statistics.median(per_judgment):.2f} | {_percentile(per_judgment, 0.95):.2f} |"
            f" {statistics.median(per_page):.2f} | {_percentile(per_page, 0.95):.2f} |"
            f" {device} |"
        )
    lines.append("")
    if report.probe is not None:
        lines += [
            f"Vision-model timing probe: {report.probe.pages} pages in"
            f" {report.probe.seconds:.1f} s on {report.probe.device},"
            f" {report.probe.seconds_per_page:.2f} s/page.",
            "",
        ]
    lines += [
        f"Projection to the {SCANS:,} scans on this machine, from the measured s/page and the"
        " sample's mean pages per Judgment:",
        "",
        "| Parse | Seconds/page | Mean pages per Judgment | Projected time |",
        "|---|---|---|---|",
        *_projection_rows(report),
        "",
    ]
    return lines


def _metas(report: ParsingReport, name: str) -> list[dict]:
    """The cache sidecars of one parse: its real parse time, even when this run skipped the parse."""
    return [meta for (parse_name, _path), meta in report.parse_meta.items() if parse_name == name]


def _per_page(report: ParsingReport, name: str) -> list[float]:
    return [float(meta["seconds_per_page"]) for meta in _metas(report, name)]


def _percentile(values: Sequence[float], q: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(q * len(ordered)))] if ordered else 0.0


def _pages_per_judgment(report: ParsingReport) -> float:
    metas = _metas(report, DOCLING_OCR) or _metas(report, DOCLING_TEXT_LAYER)
    return statistics.fmean(int(meta["pages"]) for meta in metas) if metas else 0.0


def _projection_rows(report: ParsingReport) -> list[str]:
    pages = _pages_per_judgment(report)
    rows: list[str] = []
    for parse in [*_main_parses(report)[1:], *_vlm_parses(report)]:
        per_page = _per_page(report, parse.name)
        if not per_page or not pages:
            continue
        seconds = statistics.median(per_page) * pages * SCANS
        rows.append(
            f"| {parse.label} | {statistics.median(per_page):.2f} | {pages:.1f} | {_duration(seconds)} |"
        )
    return rows


def _projected_seconds(report: ParsingReport, name: str) -> float:
    per_page = _per_page(report, name)
    pages = _pages_per_judgment(report)
    return statistics.median(per_page) * pages * SCANS if per_page and pages else 0.0


def _duration(seconds: float) -> str:
    if seconds < 90:
        return f"{seconds:.0f} s"
    if seconds < 5400:
        return f"{seconds / 60:.0f} min"
    if seconds < 172800:
        return f"{seconds / 3600:.1f} h"
    return f"{seconds / 86400:.1f} days"


def _subset_row(report: ParsingReport, parse: ParseResult) -> str:
    subset = set(report.vlm_sample)
    stats = [j for j in parse.judgments if j.path in subset]
    cases = [c for c in parse.cases if parse.case_paths.get(c.case_id) in subset]
    values = _recall(cases, parse.outcomes)
    citations = sum(j.citations for j in stats)
    resolved = sum(j.resolved for j in stats)
    rate = f"{resolved / citations:.1%}" if citations else "–"
    cells = [
        parse.label,
        str(len(stats)),
        f"{_mean([j.unknown_share for j in stats]):.4f}",
        str(citations),
        rate,
        str(len(cases)),
        f"{_mean(values):.4f}",
    ]
    return "| " + " | ".join(cells) + " |"


def _paired_rows(report: ParsingReport) -> list[str]:
    parses = {parse.name: parse for parse in [*_main_parses(report), *_vlm_parses(report)]}
    subset = set(report.vlm_sample)
    baselines = (
        [
            ("existing", DOCLING_VLM),
            (DOCLING_TEXT_LAYER, DOCLING_VLM),
            (DOCLING_OCR, DOCLING_VLM),
        ]
        if any(parse.name in VLM_PARSES for parse in report.parses.values())
        else [
            ("existing", DOCLING_TEXT_LAYER),
            ("existing", DOCLING_OCR),
            (DOCLING_TEXT_LAYER, DOCLING_OCR),
        ]
    )
    rows: list[str] = []
    for baseline, other in baselines:
        left, right = parses.get(baseline), parses.get(other)
        if left is None or right is None:
            continue
        left_by_path = {j.path: j for j in left.judgments if j.path in subset}
        right_by_path = {j.path: j for j in right.judgments if j.path in subset}
        shared = sorted(set(left_by_path) & set(right_by_path))
        if not shared:
            continue
        cells = [f"{left.label} to {right.label}", str(len(shared))]
        for metric in ("unknown_share", "citations", "resolution"):
            if metric == "resolution":
                a = [_rate(left_by_path[p]) for p in shared]
                b = [_rate(right_by_path[p]) for p in shared]
            else:
                a = [getattr(left_by_path[p], metric) for p in shared]
                b = [getattr(right_by_path[p], metric) for p in shared]
            low, high = paired_bootstrap(b, a)
            cells.append(f"{_mean(b) - _mean(a):+.4f} ({low:+.4f}–{high:+.4f})")
        rows.append("| " + " | ".join(cells) + " |")
    return rows


def _rate(stats: JudgmentStats) -> float:
    return stats.resolved / stats.citations if stats.citations else 0.0


def recommendation(report: ParsingReport) -> str:
    existing = report.parses.get("existing")
    ocr = report.parses.get(DOCLING_OCR)
    text_layer = report.parses.get(DOCLING_TEXT_LAYER)
    vlm = report.parses.get(DOCLING_VLM)
    parts: list[str] = []

    if vlm is not None and ocr is not None:
        subset = set(report.vlm_sample)
        vlm_stats = [j for j in vlm.judgments if j.path in subset]
        ocr_stats = {j.path: j for j in ocr.judgments if j.path in subset}
        shared = [j for j in vlm_stats if j.path in ocr_stats]
        if shared:
            dq = _mean([j.unknown_share - ocr_stats[j.path].unknown_share for j in shared])
            dc = _mean([j.citations - ocr_stats[j.path].citations for j in shared])
            dr = _mean([_rate(j) - _rate(ocr_stats[j.path]) for j in shared])
            vlm_recall = _mean(
                _recall(
                    [c for c in vlm.cases if vlm.case_paths.get(c.case_id) in subset],
                    vlm.outcomes,
                )
            )
            ocr_recall = _mean(
                _recall(
                    [c for c in ocr.cases if ocr.case_paths.get(c.case_id) in subset],
                    ocr.outcomes,
                )
            )
            parts.append(
                f"On the {len(shared)} shared subset Judgments, the vision model against fresh OCR:"
                f" unknown-token share {dq:+.4f} (negative is better), Citation count {dc:+.1f},"
                f" Resolution rate {dr:+.1%}, recall@50 {vlm_recall:.4f} against {ocr_recall:.4f}"
                f" (too few cases to rely on)."
            )
            if dq <= -0.02 and dc >= 0 and dr >= 0:
                parts.append(
                    "Those numbers support asking for GPU time for a vision-model re-OCR of every"
                    f" scan. {_gpu_projection(report)}"
                )
                return " ".join(parts)
            parts.append(
                "Those numbers do not clearly beat fresh OCR, so the choice stays between fresh OCR"
                " and the existing text."
            )

    if existing is None:
        parts.append("No existing-text measurement; the comparison cannot give a recommendation.")
        return " ".join(parts)
    base = _mean(_recall(existing.cases, existing.outcomes))
    if ocr is None:
        parts.append(
            f"Fresh OCR was not measured. Existing BM25 recall@50 {base:.4f}; keep the existing text"
            " until a fresh-OCR run says otherwise."
        )
        return " ".join(parts)
    fresh = _mean(_recall(ocr.cases, ocr.outcomes))
    gain = fresh - base
    quality = _mean([j.unknown_share for j in existing.judgments]) - _mean(
        [j.unknown_share for j in ocr.judgments]
    )
    projected = _projected_seconds(report, DOCLING_OCR)
    parts.append(
        f"Fresh OCR against the existing text on the sample: BM25 recall@50 {fresh:.4f} against"
        f" {base:.4f} ({gain:+.4f}); unknown-token share {quality:+.4f} (positive means fewer"
        f" unknown tokens); Citation count {ocr.citations} against {existing.citations}; Resolution"
        f" rate {ocr.resolution_rate:.1%} against {existing.resolution_rate:.1%}; projected time"
        f" for every scan {_duration(projected) if projected else 'unknown'}."
    )
    if text_layer is not None:
        layer = _mean(_recall(text_layer.cases, text_layer.outcomes))
        parts.append(
            f"The text-layer parse (layout alone) gives recall@50 {layer:.4f}, so layout is not the"
            " main change."
        )
    decades = _better_decades(existing, ocr)
    if gain <= 0:
        parts.append("Keep the existing text: fresh OCR is not better on BM25 recall@50.")
    else:
        where = (
            ", ".join(
                f"{decade} ({len([c for c in ocr.cases if c.citing_decade == decade])} cases)"
                for decade in decades
            )
            if decades
            else "none"
        )
        parts.append(
            "A full re-OCR of every scan is a large cost for this gain. The decades where the"
            f" point estimate is higher are {where}; the 1950s and 1960s cells have few cases, so"
            " read them with their intervals. The owner decides: re-OCR only those decades, or keep"
            " the existing text."
        )
    return " ".join(parts)


def _better_decades(existing: ParseResult, ocr: ParseResult) -> list[str]:
    decades: list[str] = []
    for decade in sorted({j.decade for j in ocr.judgments}):
        old = [c for c in existing.cases if c.citing_decade == decade]
        new = [c for c in ocr.cases if c.citing_decade == decade]
        if _mean(_recall(new, ocr.outcomes)) > _mean(_recall(old, existing.outcomes)):
            decades.append(decade)
    return decades


def _gpu_projection(report: ParsingReport) -> str:
    pages = _pages_per_judgment(report)
    if report.probe is None or not pages:
        return "No vision timing probe was recorded."
    seconds = report.probe.seconds_per_page * pages * SCANS
    if report.probe.device == "cuda":
        return f"Projected GPU time: {_duration(seconds)}."
    return (
        f"The measured probe ran on the CPU ({report.probe.seconds_per_page:.2f} s/page), so the GPU"
        f" time is not measured; the CPU projection is {_duration(seconds)}. Measure 5 pages on the"
        " GPU before the full run."
    )
