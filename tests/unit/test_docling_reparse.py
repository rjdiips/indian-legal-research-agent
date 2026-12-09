"""The Docling re-parse core, with a fake parser (ticket 17). No Docling, no PDF, no database."""

import io
import tarfile

from indian_sc_judgments_mcp.corpus.fetch import english_tar_keys, local_path
from legal_agent.parsing.docling_reparse import (
    ParsedDoc,
    parse_sample,
    read_parse,
)


class FakeParser:
    name = "docling-fake-1"

    def __init__(self, text: str = "A v. B\n1. The parsed text."):
        self.text = text
        self.calls: list[bytes] = []

    def parse(self, pdf: bytes) -> ParsedDoc:
        self.calls.append(pdf)
        return ParsedDoc(self.text, pages=2)


def _tar(home, year: int, files: dict[str, bytes]) -> None:
    path = local_path(home, english_tar_keys(year)[1])
    path.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(path, "w") as tar:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))


def test_each_pdf_is_parsed_and_written_next_to_the_existing_text(tmp_path):
    home = tmp_path
    _tar(home, 2099, {"2099_1_1_10_EN.pdf": b"first pdf", "2099_1_2_20_EN.pdf": b"second pdf"})
    parser = FakeParser("Docling text.")

    report = parse_sample([("2099_1_1_10", 2099), ("2099_1_2_20", 2099)], data_home=home, parser=parser)

    assert report.parsed == 2 and report.pages == 4
    assert parser.calls == [b"first pdf", b"second pdf"]
    assert read_parse(home, "2099_1_1_10")["docling_version"] == "docling-fake-1"
    assert read_parse(home, "2099_1_1_10")["seconds_per_page"] >= 0
    assert (home / "text" / "docling" / "2099_1_1_10.txt").read_text() == "Docling text."
    assert not (home / "text" / "clean" / "2099_1_1_10.txt").exists()


def test_a_rerun_skips_judgments_parsed_by_the_same_version(tmp_path):
    _tar(tmp_path, 2099, {"2099_1_1_10_EN.pdf": b"pdf"})
    parse_sample([("2099_1_1_10", 2099)], data_home=tmp_path, parser=FakeParser())

    parser = FakeParser()
    report = parse_sample([("2099_1_1_10", 2099)], data_home=tmp_path, parser=parser)

    assert report.skipped == 1 and parser.calls == []


def test_a_new_parser_version_parses_again(tmp_path):
    _tar(tmp_path, 2099, {"2099_1_1_10_EN.pdf": b"pdf"})
    parse_sample([("2099_1_1_10", 2099)], data_home=tmp_path, parser=FakeParser())
    newer = FakeParser()
    newer.name = "docling-fake-2"

    report = parse_sample([("2099_1_1_10", 2099)], data_home=tmp_path, parser=newer)

    assert report.parsed == 1 and len(newer.calls) == 1


def test_a_missing_pdf_is_an_error_and_the_run_continues(tmp_path):
    _tar(tmp_path, 2099, {"2099_1_1_10_EN.pdf": b"pdf"})
    parser = FakeParser()

    report = parse_sample(
        [("2099_1_1_10", 2099), ("2099_1_9_90", 2099)], data_home=tmp_path, parser=parser
    )

    assert report.parsed == 1 and "2099_1_9_90" in report.errors
