"""`parsing-eval` end to end on the fixture corpus with one fake parser per parse name (ticket 18)."""

import datetime as dt
import io
import tarfile

import pytest
from test_cite import _corpus

from indian_sc_judgments_mcp.citations.run import cite
from indian_sc_judgments_mcp.corpus.fetch import english_tar_keys, local_path
from indian_sc_judgments_mcp.search.index import build_chunks
from legal_agent.db.migrate import MIGRATIONS_DIR, migrate
from legal_agent.eval.mask import mask_cases
from legal_agent.eval.parsing_eval import parsing_eval, recommendation, write_parsing_report
from legal_agent.parsing.docling_reparse import (
    DOCLING_OCR,
    DOCLING_TEXT_LAYER,
    DOCLING_VLM,
    DOCLING_VLM_2B,
    ParsedDoc,
    cache_key,
    write_sample,
    write_vlm_sample,
)

pytestmark = pytest.mark.integration

CITING = "2099_1_1_10"
EARLY = "1990_1_1_1"
FILL = (
    "The learned counsel submitted that the principle is settled and that the High Court was wrong "
    "to depart from it when it refused relief on the facts of this particular matter before us today. "
)
TEXT = (
    "A v. B\nThe Judgment of the Court was delivered by X, J.\n"
    f"1. {FILL} The rule in [1990] 1 SCR 99 applies; the word zyzzyva marks this passage.\n"
)
EARLY_TEXT = f"C v. D\nThe Judgment of the Court was delivered by Y, J.\n1. {FILL} The word zyzzyva.\n"
OWN = {
    CITING: dict(decision_date=dt.date(2000, 1, 1)),
    EARLY: dict(citation="[1990] 1 S.C.R. 99", decision_date=dt.date(1980, 1, 1), title="C versus D"),
}


class FakeParser:
    def __init__(self, name, text=TEXT, *, settings=None, device="cpu"):
        self.name = name
        self.text = text
        self.settings = settings or {"docling_version": "fake-1", "device": device}
        self.device = device
        self.calls = 0

    @property
    def cache_key(self):
        return cache_key(self.name, self.settings)

    def parse(self, pdf: bytes, page_range=None) -> ParsedDoc:
        self.calls += 1
        return ParsedDoc(self.text, pages=3)

    def fall_back_to_cpu(self) -> bool:
        return False


def _tar(home, files: dict[str, str]) -> None:
    path = local_path(home, english_tar_keys(2099)[1])
    path.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(path, "w") as tar:
        for name, text in files.items():
            data = text.encode()
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))


@pytest.fixture
def home(conn, tmp_path):
    home = _corpus(conn, tmp_path, {CITING: TEXT, EARLY: EARLY_TEXT}, {}, own=OWN)
    cite(conn, data_home=home)
    migrate(conn, MIGRATIONS_DIR)
    build_chunks(conn, data_home=home)  # mask needs the windows and the term frequencies
    mask_cases(conn, data_home=home)
    conn.execute("UPDATE masked_cases SET text_quality = 'ocr'")
    _tar(home, {f"{CITING}_EN.pdf": TEXT.encode().hex()})
    return home


def _run(conn, home, postgres_url, tmp_path, *, vlm_text=TEXT):
    sample = tmp_path / "sample.json"
    vlm_sample = tmp_path / "vlm.json"
    write_sample([CITING], sample)
    write_vlm_sample([CITING], vlm_sample)
    parsers = [
        FakeParser(DOCLING_TEXT_LAYER),
        FakeParser(
            DOCLING_OCR,
            "A v. B\nThe Judgment of the Court was delivered by X, J.\n"
            f"1. {FILL} The rule in [1990] 1 SCR 99 applies; t!ie word zyzzyva marks this.\n",
        ),
        FakeParser(DOCLING_VLM, vlm_text, device="cpu"),
    ]
    return parsing_eval(
        conn,
        data_home=home,
        dsn=postgres_url,
        parsers=parsers,
        sample_path=sample,
        vlm_sample_path=vlm_sample,
        skipped={DOCLING_VLM_2B: "skipped: GPU memory"},
    )


def test_each_parse_is_measured_and_the_report_names_them(conn, home, postgres_url, tmp_path):
    report = _run(conn, home, postgres_url, tmp_path)

    path = write_parsing_report(conn, report, tmp_path / "reports")
    text = path.read_text()

    assert set(report.parses) == {"existing", DOCLING_TEXT_LAYER, DOCLING_OCR, DOCLING_VLM}
    assert all(parse.citations >= 1 for parse in report.parses.values())
    assert report.probe is not None and report.probe.pages == 3
    for label in (
        "Existing text",
        "Docling, text layer",
        "Docling, fresh OCR (Tesseract)",
        "Docling VLM, Granite Docling V2 500M",
        "citation",
        "Citation count",
        "Resolution rate",
        "Masked cases",
        "recall@50",
        "Text quality",
        "Parse time",
        "Vision model on the 40-Judgment subset",
        "Paired per-Judgment differences",
        "skipped: GPU memory",
        "Recommendation",
    ):
        assert label.lower() in text.lower()
    assert "only the query side changes" in text
    assert "hybrid" not in text.lower()
    assert "per page" in text.lower() or "s/page" in text.lower()


def test_the_fake_parsers_reproduce_the_same_masked_case(conn, home, postgres_url, tmp_path):
    report = _run(conn, home, postgres_url, tmp_path)

    def cases(name):
        return {c.case_id: (c.query, c.gold) for c in report.parses[name].cases}

    assert cases(DOCLING_TEXT_LAYER) == cases("existing")
    assert cases(DOCLING_VLM) == cases("existing")


def test_the_ocr_noise_shows_in_its_text_quality(conn, home, postgres_url, tmp_path):
    report = _run(conn, home, postgres_url, tmp_path)

    existing = report.parses["existing"].judgments[0].unknown_share
    fresh = report.parses[DOCLING_OCR].judgments[0].unknown_share

    assert fresh > existing


def test_the_settings_and_the_probe_reach_the_report(conn, home, postgres_url, tmp_path):
    report = _run(conn, home, postgres_url, tmp_path)

    settings = report.parses[DOCLING_VLM].settings
    assert settings["docling_version"] == "fake-1" and settings["device"] == "cpu"
    assert "fake-1" in recommendation(report) or "recall@50" in recommendation(report)
    text = write_parsing_report(conn, report, tmp_path / "reports").read_text()
    assert "fake-1" in text and "5-page" not in text  # the probe here is one fake of 3 pages
