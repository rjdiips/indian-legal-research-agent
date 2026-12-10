"""The Docling re-parse core, with fake parsers (tickets 17-18). No Docling, no PDF, no database."""

import io
import tarfile

import pytest

from indian_sc_judgments_mcp.corpus.fetch import english_tar_keys, local_path
from legal_agent.parsing import docling_reparse
from legal_agent.parsing.docling_reparse import (
    DOCLING_VLM_2B,
    ParsedDoc,
    ParserUnavailable,
    build_parser,
    cache_key,
    parse_sample,
    parse_text_path,
    read_parse,
)


class FakeParser:
    def __init__(self, text: str = "A v. B\n1. The parsed text.", settings: dict | None = None):
        self.name = "docling-fake"
        self.settings = settings or {"version": "1"}
        self.text = text
        self.calls: list[tuple[bytes, tuple[int, int] | None]] = []

    @property
    def cache_key(self) -> str:
        return cache_key(self.name, self.settings)

    def parse(self, pdf: bytes, page_range: tuple[int, int] | None = None) -> ParsedDoc:
        self.calls.append((pdf, page_range))
        return ParsedDoc(self.text, pages=2)


def _tar(home, year: int, files: dict[str, bytes]) -> None:
    path = local_path(home, english_tar_keys(year)[1])
    path.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(path, "w") as tar:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))


def test_the_cache_key_is_stable_and_settings_order_does_not_matter():
    assert cache_key("docling-ocr", {"a": 1, "b": 2}) == cache_key("docling-ocr", {"b": 2, "a": 1})
    assert cache_key("docling-ocr", {"a": 1}) != cache_key("docling-ocr", {"a": 2})
    assert cache_key("docling-ocr", {"a": 1}) != cache_key("docling-text-layer", {"a": 1})


def test_each_pdf_is_parsed_and_written_under_the_parser_key(tmp_path):
    home = tmp_path
    _tar(home, 2099, {"2099_1_1_10_EN.pdf": b"first pdf", "2099_1_2_20_EN.pdf": b"second pdf"})
    parser = FakeParser("Docling text.")

    report = parse_sample([("2099_1_1_10", 2099), ("2099_1_2_20", 2099)], data_home=home, parser=parser)

    assert report.parsed == 2 and report.pages == 4
    assert [pdf for pdf, _pages in parser.calls] == [b"first pdf", b"second pdf"]
    meta = read_parse(home, parser.cache_key, "2099_1_1_10")
    assert meta["parser"] == "docling-fake" and meta["seconds_per_page"] >= 0
    assert parse_text_path(home, parser.cache_key, "2099_1_1_10").read_text() == "Docling text."
    assert not (home / "text" / "clean" / "2099_1_1_10.txt").exists()


def test_a_rerun_skips_judgments_parsed_by_the_same_settings(tmp_path):
    _tar(tmp_path, 2099, {"2099_1_1_10_EN.pdf": b"pdf"})
    parse_sample([("2099_1_1_10", 2099)], data_home=tmp_path, parser=FakeParser())

    parser = FakeParser()
    report = parse_sample([("2099_1_1_10", 2099)], data_home=tmp_path, parser=parser)

    assert report.skipped == 1 and parser.calls == []


def test_changed_settings_parse_again(tmp_path):
    _tar(tmp_path, 2099, {"2099_1_1_10_EN.pdf": b"pdf"})
    parse_sample([("2099_1_1_10", 2099)], data_home=tmp_path, parser=FakeParser())

    newer = FakeParser(settings={"version": "2"})
    report = parse_sample([("2099_1_1_10", 2099)], data_home=tmp_path, parser=newer)

    assert report.parsed == 1 and len(newer.calls) == 1


def test_a_missing_pdf_is_an_error_and_the_run_continues(tmp_path):
    _tar(tmp_path, 2099, {"2099_1_1_10_EN.pdf": b"pdf"})
    parser = FakeParser()

    report = parse_sample([("2099_1_1_10", 2099), ("2099_1_9_90", 2099)], data_home=tmp_path, parser=parser)

    assert report.parsed == 1 and "2099_1_9_90" in report.errors


def test_a_page_range_is_passed_to_the_parser(tmp_path):
    _tar(tmp_path, 2099, {"2099_1_1_10_EN.pdf": b"pdf"})
    parser = FakeParser()

    report = parse_sample([("2099_1_1_10", 2099)], data_home=tmp_path, parser=parser, page_range=(1, 5))

    assert parser.calls == [(b"pdf", (1, 5))] and report.parsed == 1


def test_the_2b_model_is_skipped_when_the_gpu_memory_is_not_free(monkeypatch):
    monkeypatch.setattr(docling_reparse, "free_gpu_bytes", lambda: 0)

    with pytest.raises(ParserUnavailable, match="skipped: GPU memory"):
        build_parser(DOCLING_VLM_2B, threads=16)
