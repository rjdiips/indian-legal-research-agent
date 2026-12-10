"""The fixed parsing sample, the Docling parses and their resumable cache (tickets 17-18).

The sample is 200 Citing Judgments that have Masked cases. It is stratified by decade and Text
quality, chosen by the stable hash of the path, and at least 150 of them are `ocr`. The vision-model
subset is 40 `ocr` Judgments from that sample, stratified by decade. Both lists are committed.

Each PDF comes from its Reporter year's tar. Every parse writes its text under its own cache key, so
two parses of the same Judgment never overwrite each other and a rerun of one parse skips the
Judgments it finished. The cache key is the parser name and its settings, including the Docling
version; a changed setting parses again. The text goes to
`<data_home>/text/parsed/<cache_key>/<path>.txt`, with its parse time and device in `<path>.json`
beside it. It never writes over the cleaned text.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import hashlib
import io
import json
import math
import os
import re
import tarfile
import time
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

import psycopg

from indian_sc_judgments_mcp.corpus.extract import PDF_SUFFIX, write_atomic
from indian_sc_judgments_mcp.corpus.fetch import english_tar_keys, local_path
from legal_agent.db.corpus import snapshot_manifest

SAMPLE_SIZE = 200
MIN_OCR = 150
VLM_SAMPLE_SIZE = 40
SAMPLE_PATH = Path(__file__).with_name("parsing_sample.json")
VLM_SAMPLE_PATH = Path(__file__).with_name("parsing_vlm_sample.json")

# The model weights (500M at 16-bit is about 1 GB), so the rule tries the GPU only when this much is
# free; an out-of-memory error still falls back to the CPU. The 2B model needs much more headroom.
VLM_500M_BYTES = int(1.2 * 1024**3)
VLM_2B_BYTES = 6 * 1024**3
VLM_SCALE = 2.0  # Docling's default page scale; the token cap bounds the CPU run
VLM_MAX_NEW_TOKENS = 2048
GPU_MEMORY_REASON = "skipped: GPU memory"

DOCLING_TEXT_LAYER = "docling-text-layer"
DOCLING_OCR = "docling-ocr"
DOCLING_VLM = "docling-vlm"
DOCLING_VLM_2B = "docling-vlm-2b"
DOCLING_PARSERS = (DOCLING_TEXT_LAYER, DOCLING_OCR, DOCLING_VLM, DOCLING_VLM_2B)
GRANITE_DOCLING_V2_500M = "ibm-granite/granite-docling-v2-500m"
GRANITE_DOCLING_V2_2B = "ibm-granite/granite-docling-v2-2b"


@dataclass(frozen=True)
class ParsedDoc:
    text: str
    pages: int


class ParserUnavailable(RuntimeError):
    """A parse that the ticket says to skip, with the reason the report gives."""


class Parser(Protocol):
    name: str
    settings: Mapping[str, Any]

    @property
    def cache_key(self) -> str: ...

    def parse(self, pdf: bytes, page_range: tuple[int, int] | None = None) -> ParsedDoc: ...

    def fall_back_to_cpu(self) -> bool:
        """Switch to the CPU after an out-of-memory error. True when the parser changed."""
        ...


def cache_key(name: str, settings: Mapping[str, Any]) -> str:
    """The parser name and a digest of its settings. Settings order does not matter."""
    digest = hashlib.sha256(json.dumps(settings, sort_keys=True, default=str).encode("utf-8")).hexdigest()[
        :12
    ]
    safe = re.sub(r"[^a-z0-9_.-]+", "-", name.lower()).strip("-")
    return f"{safe}-{digest}"


def _docling_version() -> str:
    from importlib.metadata import version

    return version("docling")


def free_gpu_bytes() -> int:
    """Free memory on the first GPU, or 0 when there is no usable GPU."""
    try:
        import torch

        if not torch.cuda.is_available():
            return 0
        free, _total = torch.cuda.mem_get_info()
        return int(free)
    except Exception:
        return 0


class DoclingTextLayerParser:
    """Docling with the PDF's text layer. OCR reads only image areas that hold no text."""

    name = DOCLING_TEXT_LAYER

    def __init__(self, *, threads: int = 16) -> None:
        from docling.datamodel.accelerator_options import AcceleratorDevice, AcceleratorOptions
        from docling.datamodel.pipeline_options import OcrAutoOptions, PdfPipelineOptions

        self.device = "cpu"
        self.settings = {
            "docling_version": _docling_version(),
            "device": "cpu",
            "threads": threads,
            "do_ocr": False,
            "ocr_engine": "none (PDF text layer only)",
            "ocr_mode": "none",
            "force_full_page_ocr": False,
            "do_table_structure": False,
        }
        self._cache_key = cache_key(self.name, self.settings)
        _be_nice()
        options = PdfPipelineOptions(
            accelerator_options=AcceleratorOptions(device=AcceleratorDevice.CPU, num_threads=threads)
        )
        # The text layer is the measurement. OCR is off, so this parse isolates Docling's layout.
        # Judgments have almost no tables, and the table model costs several seconds a page on CPU.
        options.do_ocr = False
        options.ocr_options = OcrAutoOptions()
        options.do_table_structure = False
        self._make_converter(options)

    def _make_converter(self, options) -> None:
        from docling.datamodel.base_models import InputFormat
        from docling.document_converter import DocumentConverter, PdfFormatOption

        self.converter = DocumentConverter(
            format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)}
        )

    @property
    def cache_key(self) -> str:
        return self._cache_key

    def parse(self, pdf: bytes, page_range: tuple[int, int] | None = None) -> ParsedDoc:
        return _convert(self.converter, pdf, page_range)

    def fall_back_to_cpu(self) -> bool:
        return False


class DoclingOcrParser:
    """Docling with a fresh OCR of every page, through the Tesseract CLI."""

    name = DOCLING_OCR

    def __init__(self, *, threads: int = 16) -> None:
        from docling.datamodel.accelerator_options import AcceleratorDevice, AcceleratorOptions
        from docling.datamodel.pipeline_options import (
            OcrMode,
            PdfPipelineOptions,
            TesseractCliOcrOptions,
        )

        self.device = "cpu"
        self.settings = {
            "docling_version": _docling_version(),
            "device": "cpu",
            "threads": threads,
            "do_ocr": True,
            "ocr_engine": "tesseract-cli",
            "ocr_mode": "full_page",
            "force_full_page_ocr": True,
            "lang": ["eng"],
            "tesseract_cmd": "/usr/bin/tesseract",
            "tesseract_version": _tesseract_version(),
            "do_table_structure": False,
        }
        self._cache_key = cache_key(self.name, self.settings)
        _be_nice()
        options = PdfPipelineOptions(
            accelerator_options=AcceleratorOptions(device=AcceleratorDevice.CPU, num_threads=threads)
        )
        options.do_ocr = True
        options.ocr_options = TesseractCliOcrOptions(
            mode=OcrMode.FULL_PAGE, lang=["eng"], tesseract_cmd="/usr/bin/tesseract"
        )
        options.do_table_structure = False
        self._make_converter(options)

    def _make_converter(self, options) -> None:
        from docling.datamodel.base_models import InputFormat
        from docling.document_converter import DocumentConverter, PdfFormatOption

        self.converter = DocumentConverter(
            format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)}
        )

    @property
    def cache_key(self) -> str:
        return self._cache_key

    def parse(self, pdf: bytes, page_range: tuple[int, int] | None = None) -> ParsedDoc:
        return _convert(self.converter, pdf, page_range)

    def fall_back_to_cpu(self) -> bool:
        return False


class DoclingVlmParser:
    """Docling's vision pipeline with Granite Docling V2. The GPU when the model fits, else CPU.

    `gpu_only` is the 2B model's rule: no CPU run, and the parser reports `ParserUnavailable` when
    the GPU memory is not free. On a GPU out-of-memory error the 500M model retries on the CPU.
    """

    def __init__(
        self,
        *,
        name: str,
        model_id: str,
        model_bytes: int,
        preset: str,
        threads: int = 16,
        gpu_only: bool = False,
    ) -> None:
        self.name = name
        self.model_id = model_id
        self.model_bytes = model_bytes
        self.preset = preset
        self.threads = threads
        self.gpu_only = gpu_only
        free = free_gpu_bytes()
        self.device = "cuda" if free >= model_bytes else "cpu"
        if gpu_only and self.device != "cuda":
            raise ParserUnavailable(GPU_MEMORY_REASON)
        self.settings = {
            "docling_version": _docling_version(),
            "model_id": model_id,
            "preset": preset,
            "device": self.device,
            "threads": threads,
            "scale": VLM_SCALE,
            "max_new_tokens": VLM_MAX_NEW_TOKENS,
        }
        # The device is an execution detail, not a parse setting: a CPU fallback must not write a
        # second copy of the same text under a different key.
        self._cache_key = cache_key(
            self.name, {key: value for key, value in self.settings.items() if key != "device"}
        )
        if self.device == "cpu":
            _be_nice()
        self._build()

    def _build(self) -> None:
        from docling.datamodel.accelerator_options import AcceleratorDevice, AcceleratorOptions
        from docling.datamodel.base_models import InputFormat
        from docling.datamodel.pipeline_options import VlmConvertOptions, VlmPipelineOptions
        from docling.datamodel.vlm_engine_options import TransformersVlmEngineOptions
        from docling.document_converter import DocumentConverter, PdfFormatOption
        from docling.pipeline.vlm_pipeline import VlmPipeline

        device = AcceleratorDevice.CUDA if self.device == "cuda" else AcceleratorDevice.CPU
        engine = TransformersVlmEngineOptions(
            device=device,
            torch_dtype="bfloat16" if self.device == "cuda" else "float32",
        )
        vlm_options = VlmConvertOptions.from_preset(self.preset, engine_options=engine)
        vlm_options.scale = VLM_SCALE
        vlm_options.model_spec.max_new_tokens = VLM_MAX_NEW_TOKENS
        options = VlmPipelineOptions(
            accelerator_options=AcceleratorOptions(device=device, num_threads=self.threads),
            vlm_options=vlm_options,
        )
        self.converter = DocumentConverter(
            format_options={
                InputFormat.PDF: PdfFormatOption(pipeline_cls=VlmPipeline, pipeline_options=options)
            }
        )

    @property
    def cache_key(self) -> str:
        return self._cache_key

    def parse(self, pdf: bytes, page_range: tuple[int, int] | None = None) -> ParsedDoc:
        return _convert(self.converter, pdf, page_range)

    def fall_back_to_cpu(self) -> bool:
        if self.gpu_only or self.device == "cpu":
            return False
        self.device = "cpu"
        self.settings = {**self.settings, "device": "cpu"}
        _be_nice()
        self._build()
        return True


def build_parser(name: str, *, threads: int = 16) -> Parser:
    """The parser for a parse name. Raises `ParserUnavailable` when the ticket says to skip it."""
    if name == DOCLING_TEXT_LAYER:
        return DoclingTextLayerParser(threads=threads)
    if name == DOCLING_OCR:
        return DoclingOcrParser(threads=threads)
    if name == DOCLING_VLM:
        return DoclingVlmParser(
            name=DOCLING_VLM,
            model_id=GRANITE_DOCLING_V2_500M,
            model_bytes=VLM_500M_BYTES,
            preset="granite_docling_v2_500m",
            threads=threads,
        )
    if name == DOCLING_VLM_2B:
        return DoclingVlmParser(
            name=DOCLING_VLM_2B,
            model_id=GRANITE_DOCLING_V2_2B,
            model_bytes=VLM_2B_BYTES,
            preset="granite_docling_v2_2b",
            threads=threads,
            gpu_only=True,
        )
    raise ValueError(f"unknown parser {name!r}; choose from {', '.join(DOCLING_PARSERS)}")


def _tesseract_version() -> str:
    import subprocess

    try:
        out = subprocess.run(
            ["/usr/bin/tesseract", "--version"], capture_output=True, text=True, check=False
        ).stdout
        match = re.search(r"tesseract\s+(\S+)", out)
        return match[1] if match else "unknown"
    except OSError:
        return "unknown"


def _convert(converter, pdf: bytes, page_range: tuple[int, int] | None) -> ParsedDoc:
    from docling.datamodel.base_models import DocumentStream

    kwargs = {"page_range": page_range} if page_range else {}
    result = converter.convert(DocumentStream(name="judgment.pdf", stream=io.BytesIO(pdf)), **kwargs)
    document = result.document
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
    device: str = "cpu"


def parse_dir(data_home: Path, key: str) -> Path:
    return Path(data_home) / "text" / "parsed" / key


def parse_text_path(data_home: Path, key: str, path: str) -> Path:
    return parse_dir(data_home, key) / f"{path}.txt"


def parse_meta_path(data_home: Path, key: str, path: str) -> Path:
    return parse_dir(data_home, key) / f"{path}.json"


def read_parse(data_home: Path, key: str, path: str) -> dict | None:
    try:
        return json.loads(parse_meta_path(data_home, key, path).read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def select_sample(
    conn: psycopg.Connection,
    *,
    size: int = SAMPLE_SIZE,
    min_ocr: int = MIN_OCR,
    snapshot_id: str | None = None,
) -> list[str]:
    """A stable-hash sample of Citing Judgments with Masked cases, at least `min_ocr` of them `ocr`.

    Quality and decade are the strata. The OCR quota and the rest are each spread over the strata
    in proportion to how many Judgments they hold, with at least one per stratum when it can fit.
    """
    snapshot_id = snapshot_id or snapshot_manifest(conn)["snapshot_id"]
    rows = conn.execute(
        "SELECT DISTINCT m.citing_path, j.decision_date, m.text_quality"
        " FROM masked_cases m JOIN judgments j ON j.path = m.citing_path"
        " WHERE m.snapshot_id = %s",
        [snapshot_id],
    ).fetchall()
    ocr: dict[str, list[str]] = defaultdict(list)
    other: dict[str, list[str]] = defaultdict(list)
    for path, date, quality in rows:
        if (quality or "unknown") == "ocr":
            ocr[_decade(date)].append(path)
        else:
            other[_decade(date)].append(path)
    for paths in (*ocr.values(), *other.values()):
        paths.sort(key=_stable)
    ocr_count = sum(len(paths) for paths in ocr.values())
    ocr_quota = min(size, ocr_count, max(0, min_ocr))
    chosen = _pick(ocr, ocr_quota) + _pick(other, size - ocr_quota)
    chosen.sort(key=_stable)
    return chosen


def _pick(strata: Mapping[str, Sequence[str]], quota: int) -> list[str]:
    if quota <= 0:
        return []
    allocation = _allocate({key: len(paths) for key, paths in strata.items()}, quota)
    return [path for key in sorted(strata) for path in strata[key][: allocation[key]]]


def select_vlm_sample(
    conn: psycopg.Connection, sample: Sequence[str], *, size: int = VLM_SAMPLE_SIZE
) -> list[str]:
    """A stable-hash subset of the sample's `ocr` Judgments, stratified by decade."""
    rows = conn.execute(
        "SELECT DISTINCT m.citing_path, j.decision_date FROM masked_cases m"
        " JOIN judgments j ON j.path = m.citing_path"
        " WHERE m.citing_path = ANY(%s) AND m.text_quality = 'ocr'",
        [list(sample)],
    ).fetchall()
    strata: dict[str, list[str]] = defaultdict(list)
    for path, date in rows:
        strata[_decade(date)].append(path)
    for paths in strata.values():
        paths.sort(key=_stable)
    chosen = _pick(strata, min(size, sum(len(paths) for paths in strata.values())))
    chosen.sort(key=_stable)
    return chosen


def write_sample(paths: Sequence[str], path: Path = SAMPLE_PATH) -> Path:
    path.write_text(json.dumps(sorted(paths), indent=2) + "\n", encoding="utf-8")
    return path


def read_sample(path: Path = SAMPLE_PATH) -> list[str]:
    return _read_list(path, "parsing sample")


def write_vlm_sample(paths: Sequence[str], path: Path = VLM_SAMPLE_PATH) -> Path:
    path.write_text(json.dumps(sorted(paths), indent=2) + "\n", encoding="utf-8")
    return path


def read_vlm_sample(path: Path = VLM_SAMPLE_PATH) -> list[str]:
    return _read_list(path, "vision-model subset")


def _read_list(path: Path, label: str) -> list[str]:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError as missing:
        raise LookupError(f"no {label} at {path}; rebuild it from the Masked cases") from missing


def parse_sample(
    judgments: Sequence[tuple[str, int]],
    *,
    data_home: Path,
    parser: Parser,
    page_range: tuple[int, int] | None = None,
    save: bool = True,
) -> ReparseReport:
    """Parse each (path, Reporter year) from its year's tar. A rerun skips finished work.

    A page range is a timed probe: it always parses, and `save=False` keeps its partial text out of
    the full cache.
    """
    report = ReparseReport(device=getattr(parser, "device", "cpu"))
    started = time.perf_counter()
    by_year: dict[int, list[str]] = defaultdict(list)
    for path, year in judgments:
        meta = read_parse(data_home, parser.cache_key, path) if page_range is None else None
        done = (
            meta is not None
            and meta.get("cache_key") == parser.cache_key
            and parse_text_path(data_home, parser.cache_key, path).is_file()
        )
        if done:
            report.skipped += 1
        else:
            by_year[year].append(path)
    for year in sorted(by_year):
        tar_path = local_path(data_home, english_tar_keys(year)[1])
        try:
            with tarfile.open(tar_path, mode="r") as tar:
                _parse_year(tar, by_year[year], data_home, parser, report, page_range=page_range, save=save)
        except (FileNotFoundError, tarfile.TarError) as missing:
            for path in by_year[year]:
                report.errors[path] = f"no readable tar at {tar_path}: {missing}"
    report.seconds = time.perf_counter() - started
    report.device = getattr(parser, "device", "cpu")
    return report


def _parse_year(
    tar: tarfile.TarFile,
    paths: Sequence[str],
    data_home: Path,
    parser: Parser,
    report: ReparseReport,
    *,
    page_range: tuple[int, int] | None = None,
    save: bool = True,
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
            parsed = parser.parse(pdf, page_range=page_range)
        except Exception as error:  # one bad PDF must not stop the sample
            if _out_of_memory(error) and parser.fall_back_to_cpu():
                report.device = getattr(parser, "device", "cpu")
                try:
                    parsed = parser.parse(pdf, page_range=page_range)
                except Exception as second:
                    report.errors[path] = f"{type(second).__name__}: {second}"
                    continue
            else:
                report.errors[path] = f"{type(error).__name__}: {error}"
                continue
        seconds = time.perf_counter() - clock
        if save:
            _save(data_home, path, parsed, parser, seconds)
        report.parsed += 1
        report.pages += parsed.pages


def _be_nice() -> None:
    """Low priority on the CPU, next to other users (the ticket's device rule)."""
    with contextlib.suppress(OSError):
        os.nice(10)


def _out_of_memory(error: Exception) -> bool:
    return "out of memory" in str(error).lower()


def _save(data_home: Path, path: str, parsed: ParsedDoc, parser: Parser, seconds: float) -> None:
    write_atomic(parse_text_path(data_home, parser.cache_key, path), parsed.text.encode("utf-8"))
    pages = max(1, parsed.pages)
    meta = {
        "path": path,
        "parser": parser.name,
        "cache_key": parser.cache_key,
        "docling_version": parser.settings.get("docling_version"),
        "device": getattr(parser, "device", "cpu"),
        "settings": dict(parser.settings),
        "pages": parsed.pages,
        "seconds": round(seconds, 3),
        "seconds_per_page": round(seconds / pages, 3),
    }
    write_atomic(
        parse_meta_path(data_home, parser.cache_key, path),
        (json.dumps(meta, sort_keys=True) + "\n").encode("utf-8"),
    )


def _allocate(counts: Mapping[str, int], size: int) -> dict[str, int]:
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


def _stable(path: str) -> str:
    return hashlib.md5(path.encode()).hexdigest()


def _decade(date: dt.date | None) -> str:
    return f"{(date.year // 10) * 10}s" if date else "no date"
