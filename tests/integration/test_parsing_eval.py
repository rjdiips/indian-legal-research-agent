"""`parsing-eval` end to end on the fixture corpus with a fake parser (ticket 18)."""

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
from legal_agent.eval.parsing_eval import parsing_eval, write_parsing_report
from legal_agent.parsing.docling_reparse import ParsedDoc, write_sample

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


class FakeEmbed:
    def __init__(self, vector):
        self.vector = vector

    def __call__(self, _query):
        return self.vector


class FakeParser:
    name = "docling-fake-1"

    def __init__(self, texts: dict[str, str]):
        self.texts = texts

    def parse(self, pdf: bytes) -> ParsedDoc:
        return ParsedDoc(self.texts[pdf.decode()], pages=3)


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
    mask_cases(conn, data_home=home)
    migrate(conn, MIGRATIONS_DIR)
    build_chunks(conn, data_home=home)
    conn.execute(
        "UPDATE chunks SET embedding = (SELECT array_agg(((ordinal * 31 + d) % 17)::float4 / 17)"
        "::halfvec(1024) FROM generate_series(1, 1024) d), embed_model = 'fake'"
    )
    _tar(home, {f"{CITING}_EN.pdf": TEXT.encode().hex()})
    return home


def _run(conn, home, postgres_url, tmp_path):
    vector = conn.execute("SELECT embedding::text FROM chunks LIMIT 1").fetchone()[0]
    sample = tmp_path / "sample.json"
    write_sample([CITING], sample)
    parser = FakeParser({TEXT.encode().hex(): TEXT})
    return parsing_eval(
        conn,
        data_home=home,
        dsn=postgres_url,
        embed=FakeEmbed([float(x) for x in vector.strip("[]").split(",")]),
        parser=parser,
        sample_path=sample,
        machine={"device": "cpu", "cpu": "test", "threads": 1, "load": "0.0"},
    )


def test_both_parses_are_measured_and_the_report_recommends(conn, home, postgres_url, tmp_path):
    report = _run(conn, home, postgres_url, tmp_path)

    path = write_parsing_report(conn, report, tmp_path / "reports")
    text = path.read_text()

    assert report.existing.citations >= 1 and report.docling.citations >= 1
    assert report.existing.cases and report.docling.cases
    assert "Existing text" in text and "Docling" in text
    for label in ("Citation count", "Resolution rate", "Masked cases", "recall@50", "Parse time"):
        assert label in text
    assert "only the query side changes" in text
    assert "Recommendation" in text
    assert "per Judgment" in text and "per page" in text


def test_the_fake_parser_reproduces_the_same_masked_query(conn, home, postgres_url, tmp_path):
    report = _run(conn, home, postgres_url, tmp_path)

    assert [c.query for c in report.docling.cases] == [c.query for c in report.existing.cases]
    assert [c.gold for c in report.docling.cases] == [c.gold for c in report.existing.cases]
