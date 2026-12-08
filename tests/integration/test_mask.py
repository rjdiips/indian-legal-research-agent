"""`mask` on a fixture corpus in Postgres (spec: tickets 05-06). Hand-written cleaned texts cite cases
with text (Gold candidates), a case without text, a same-day case and a case without a Decision date."""

import datetime as dt
import hashlib

import pytest
from test_cite import CITING, _corpus

from indian_sc_judgments_mcp.citations.run import cite
from legal_agent.eval.mask import mask_cases

pytestmark = pytest.mark.integration

FILL = (
    "The learned counsel submitted that the principle is settled and that the High Court was wrong "
    "to depart from it when it refused relief on the facts of this particular matter before us today."
)
PLAIN = "A v. B\nThe Judgment of the Court was delivered by X, J.\n1. Nothing is cited here.\n"
TEXT = (
    "A v. B (see [2013] 6 SCR 453)\nThe Judgment of the Court was delivered by X, J.\n"
    f"1. {FILL} [2013] 6 SCR 453 : [2022] 9 SCR 100, para 12, per Sikri CJ apply.\n"
    f"2. {FILL} See [1964] 3 SCR 831 on the point.\n"
    f"3. {FILL} See [1990] 1 SCR 99 on the point.\n"
    f"4. {FILL} Ramesh Kumar is the leading authority, see [2013] 6 SCR 453.\n"
    f"5. {FILL} See [1970] 1 SCR 1 and [1971] 1 SCR 1 on the point.\n"
    "6. Too short, see [2013] 6 SCR 453.\n"
)
X, Y, Z, W, V = "2013_6_453_474", "2022_9_100_120", "1964_3_831_850", "1990_1_99_120", "1970_1_1_5"
U = "1971_1_1_5"
OWN = {
    CITING: dict(decision_date=dt.date(2000, 1, 1)),
    X: dict(citation="[2013] 6 S.C.R. 453", decision_date=dt.date(1990, 1, 1), petitioner="RAMESH KUMAR",
            respondent="STATE OF PUNJAB", title="RAMESH KUMAR versus STATE OF PUNJAB"),
    Y: dict(citation="[2022] 9 S.C.R. 100", decision_date=dt.date(1995, 6, 1), petitioner="ANIL MEHTA",
            respondent="ORIENT LTD", title="ANIL MEHTA versus ORIENT LTD"),
    Z: dict(citation="[1964] 3 S.C.R. 831", decision_date=dt.date(2000, 1, 1)),  # same day as the citing
    V: dict(citation="[1970] 1 S.C.R. 1", decision_date=None),
    U: dict(citation="[1971] 1 S.C.R. 1", decision_date=None),
}  # fmt: skip
CITED = {W: dict(citation="[1990] 1 S.C.R. 99")}  # in the metadata, no text


@pytest.fixture
def home(conn, tmp_path):
    texts = {CITING: TEXT, X: PLAIN, Y: PLAIN, Z: PLAIN, V: PLAIN, U: PLAIN}
    home = _corpus(conn, tmp_path, texts, CITED, own=OWN)
    cite(conn, data_home=home)
    return home


def _cases(conn):
    return conn.execute(
        "SELECT case_id, citing_path, opinion, paragraph, as_of_date, query, gold, text_quality,"
        " snapshot_id, masker_version FROM masked_cases ORDER BY paragraph"
    ).fetchall()


def test_a_paragraph_with_two_gold_judgments_is_one_case_with_both(conn, home):
    report = mask_cases(conn, data_home=home)

    (case,) = _cases(conn)  # paragraphs 2-6 and the unnumbered block give no case
    _, path, opinion, paragraph, as_of, query, gold, quality, snapshot_id, version = case
    assert (path, opinion, paragraph, as_of) == (CITING, 1, 1, dt.date(2000, 1, 1))
    assert sorted(gold) == sorted([X, Y])
    assert "[CITATION]" in query and "6 SCR" not in query and "9 SCR" not in query
    assert query.count("[CITATION]") == 1  # the Parallel-style pair joined by a colon is one marker
    assert quality == "born_digital" and version and snapshot_id
    assert (report.cases, report.gold_judgments) == (1, 2)


def test_case_id_is_the_hash_of_path_opinion_and_paragraph(conn, home):
    mask_cases(conn, data_home=home)

    (case_id,) = conn.execute("SELECT case_id FROM masked_cases").fetchone()
    assert case_id == hashlib.sha256(f"{CITING}|1|1".encode()).hexdigest()[:32]


def test_judgments_left_out_are_counted(conn, home):
    report = mask_cases(conn, data_home=home)

    assert report.excluded == {"cited_not_earlier": 1}
    assert report.no_date_cases == 1
    assert report.dropped == {"leak_name": 1, "leak_citation": 0, "too_short": 1}
    assert report.gold_dropped == 2  # the leak_name and too_short cases cite X
    assert not conn.execute("SELECT 1 FROM masked_cases WHERE paragraph IN (2, 3, 5)").fetchall()


def test_a_rerun_gives_the_same_rows(conn, home):
    mask_cases(conn, data_home=home)
    first = _cases(conn)

    again = mask_cases(conn, data_home=home)

    assert _cases(conn) == first
    assert again.cases == 1


def test_a_case_from_an_older_snapshot_does_not_block_the_rerun(conn, home):
    # case_id is stable across Snapshots, so an older run's row has the same primary key.
    mask_cases(conn, data_home=home)
    conn.execute(
        "INSERT INTO snapshots (snapshot_id, fetched_at, manifest)"
        " VALUES ('older-snapshot', now() - interval '1 day', '{}'::jsonb)"
    )
    conn.execute("UPDATE masked_cases SET snapshot_id = 'older-snapshot'")

    again = mask_cases(conn, data_home=home)

    assert again.cases == 1
    (snapshot_id,) = conn.execute("SELECT snapshot_id FROM masked_cases").fetchone()
    assert snapshot_id != "older-snapshot"


def _report(conn, home, tmp_path):
    from legal_agent.eval.mask_report import write_masked_report

    mask_report = mask_cases(conn, data_home=home)
    return write_masked_report(conn, mask_report, tmp_path / "reports")


def test_the_report_gives_the_counts_and_a_sample(conn, home, tmp_path):
    path = _report(conn, home, tmp_path)

    text = path.read_text()
    assert path.name.startswith("masked-") and path.suffix == ".md"
    assert "| Cases | 1 |" in text and "| Gold Judgments | 2 |" in text
    assert "| 2 | 1 |" in text  # Gold set size 2: one case
    assert "| leak_name | 1 |" in text and "| too_short | 1 |" in text and "| leak_citation | 0 |" in text
    assert "| cited_not_earlier | 1 |" in text and "| no_date | 1 |" in text
    assert "Gold Judgments in the 2 cases dropped after masking: 2." in text
    assert "| 2000s | 1 |" in text  # cases by decade of the Citing Judgment
    assert "| 1990s | 2 |" in text  # Gold Judgments by decade
    assert "| string | 2 |" in text  # Gold Judgments by resolution method
    assert "| born_digital | 1 |" in text
    assert "(`para 1159, per Sikri CJ`): 1." in text
    assert "RAMESH KUMAR versus STATE OF PUNJAB" in text and "[CITATION]" in text  # the sample case
    assert "Before the first numbered paragraph (headnote, `Case Law Reference` lists) | 1 |" in text
    assert "Cited Judgments without text (one per paragraph and Judgment), by decade" in text
    assert "| 2000s | 1 |" in text.split("by decade of the Cited Judgment:")[1]


def test_two_runs_on_one_snapshot_give_the_same_file(conn, home, tmp_path):
    first = _report(conn, home, tmp_path).read_text()

    assert _report(conn, home, tmp_path).read_text() == first
