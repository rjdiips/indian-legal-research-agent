"""`mask` on a fixture corpus in Postgres (spec: tickets 05-06). Hand-written cleaned texts cite cases
with text (Gold candidates), a case without text, a same-day case and a case without a Decision date."""

import datetime as dt
import hashlib
from pathlib import Path

import pytest
from test_cite import CITING, _corpus

from indian_sc_judgments_mcp.citations.run import cite
from indian_sc_judgments_mcp.search.index import build_chunks
from legal_agent.eval.mask import mask_cases, window_case_id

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
UNNUM = "2099_1_2_20"
UNNUM_TEXT = (
    "C v. D\n"
    + " ".join([FILL] * 4)
    + " See [2013] 6 SCR 453 for the rule. "
    + " ".join([FILL] * 20)
    + " See [2022] 9 SCR 100 for the other rule. "
    + " ".join([FILL] * 4)
    + "\n"
)
X, Y, Z, W, V = "2013_6_453_474", "2022_9_100_120", "1964_3_831_850", "1990_1_99_120", "1970_1_1_5"
U = "1971_1_1_5"
OWN = {
    CITING: dict(decision_date=dt.date(2000, 1, 1)),
    UNNUM: dict(decision_date=dt.date(2020, 1, 1)),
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
    texts = {CITING: TEXT, UNNUM: UNNUM_TEXT, X: PLAIN, Y: PLAIN, Z: PLAIN, V: PLAIN, U: PLAIN}
    home = _corpus(conn, tmp_path, texts, CITED, own=OWN)
    cite(conn, data_home=home)
    build_chunks(conn, data_home=home)  # mask needs the windows and the term frequencies
    return home


def _cases(conn, source: str = "paragraph"):
    return conn.execute(
        "SELECT case_id, citing_path, opinion, paragraph, as_of_date, query, gold, text_quality,"
        " snapshot_id, masker_version FROM masked_cases WHERE source = %s ORDER BY paragraph",
        [source],
    ).fetchall()


def _all_cases(conn):
    return conn.execute(
        "SELECT case_id, citing_path, opinion, paragraph, as_of_date, query, gold, text_quality,"
        " snapshot_id, masker_version, source, window_start, window_end"
        " FROM masked_cases ORDER BY case_id"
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
    assert (report.cases, report.gold_judgments) == (3, 4)  # one paragraph and two windows
    assert report.cases_by_source == {"paragraph": 1, "window": 2}


def test_case_id_is_the_hash_of_path_opinion_and_paragraph(conn, home):
    mask_cases(conn, data_home=home)

    (case_id,) = conn.execute("SELECT case_id FROM masked_cases WHERE source = 'paragraph'").fetchone()
    assert case_id == hashlib.sha256(f"{CITING}|1|1".encode()).hexdigest()[:32]


def test_an_unnumbered_judgment_gives_one_case_per_window_with_a_citation(conn, home):
    mask_cases(conn, data_home=home)

    windows = conn.execute(
        "SELECT case_id, opinion, paragraph, as_of_date, query, gold, source, window_start, window_end"
        " FROM masked_cases WHERE source = 'window' ORDER BY window_start"
    ).fetchall()
    assert len(windows) == 2
    first, second = windows
    assert first[1:3] == (1, None) and first[3] == dt.date(2020, 1, 1)
    assert sorted(first[5]) == [X] and sorted(second[5]) == [Y]
    assert "[CITATION]" in first[4] and "6 SCR" not in first[4]
    assert "[CITATION]" in second[4] and "9 SCR" not in second[4]
    # The query is exactly one indexed body window.
    chunk_offsets = conn.execute(
        "SELECT char_start, char_end FROM chunks WHERE path = %s AND section = 'body' ORDER BY ordinal",
        [UNNUM],
    ).fetchall()
    assert (first[7], first[8]) == chunk_offsets[0]
    assert (second[7], second[8]) == chunk_offsets[-1]  # the middle window holds no Citation
    assert first[0] == window_case_id(UNNUM, 1, first[7])
    assert second[0] != first[0]


def test_a_window_case_id_is_the_hash_of_path_opinion_and_start(conn, home):
    mask_cases(conn, data_home=home)

    (case_id, start) = conn.execute(
        "SELECT case_id, window_start FROM masked_cases WHERE source = 'window' ORDER BY window_start LIMIT 1"
    ).fetchone()
    assert case_id == hashlib.sha256(f"{UNNUM}|1|{start}".encode()).hexdigest()[:32]


def test_citations_before_the_first_numbered_paragraph_still_give_no_case(conn, home):
    mask_cases(conn, data_home=home)

    # The header of CITING cites [2013] 6 SCR 453 before paragraph 1; it is not a case source.
    assert not conn.execute(
        "SELECT 1 FROM masked_cases WHERE citing_path = %s AND source = 'window'", [CITING]
    ).fetchall()


def test_judgments_left_out_are_counted(conn, home):
    report = mask_cases(conn, data_home=home)

    assert report.excluded == {"cited_not_earlier": 1}
    assert report.no_date_cases == 1
    assert report.dropped == {"leak_name": 1, "leak_citation": 0, "too_short": 1}
    assert report.gold_dropped == 2  # the leak_name and too_short cases cite X
    assert not conn.execute("SELECT 1 FROM masked_cases WHERE paragraph IN (2, 3, 5)").fetchall()


def test_a_rerun_gives_the_same_rows(conn, home):
    mask_cases(conn, data_home=home)
    first = _all_cases(conn)

    again = mask_cases(conn, data_home=home)

    assert _all_cases(conn) == first
    assert again.cases == 3


def test_a_case_from_an_older_snapshot_does_not_block_the_rerun(conn, home):
    # case_id is stable across Snapshots, so an older run's row has the same primary key.
    mask_cases(conn, data_home=home)
    conn.execute(
        "INSERT INTO snapshots (snapshot_id, fetched_at, manifest)"
        " VALUES ('older-snapshot', now() - interval '1 day', '{}'::jsonb)"
    )
    conn.execute("UPDATE masked_cases SET snapshot_id = 'older-snapshot'")

    again = mask_cases(conn, data_home=home)

    assert again.cases == 3
    snapshot_ids = {row[0] for row in conn.execute("SELECT snapshot_id FROM masked_cases")}
    assert len(snapshot_ids) == 1 and "older-snapshot" not in snapshot_ids


def _report(conn, home, tmp_path):
    from legal_agent.eval.mask_report import write_masked_report

    mask_report = mask_cases(conn, data_home=home)
    return write_masked_report(conn, mask_report, tmp_path / "reports")


def test_the_report_gives_the_counts_and_a_sample(conn, home, tmp_path):
    path = _report(conn, home, tmp_path)

    text = path.read_text()
    assert path.name.startswith("masked-") and path.suffix == ".md"
    assert "| Cases | 3 |" in text and "| Gold Judgments | 4 |" in text
    assert "| 1 | 2 |" in text and "| 2 | 1 |" in text  # Gold set sizes
    assert "| leak_name | 1 |" in text and "| too_short | 1 |" in text and "| leak_citation | 0 |" in text
    assert "| cited_not_earlier | 1 |" in text and "| no_date | 1 |" in text
    assert "| Whole name | 1 |" in text and "| Distinctive word | 0 |" in text
    assert "| Near marker | 0 |" in text
    assert "0 with a judgment-start line, 1 without" in text
    assert "Gold Judgments in the 2 cases dropped after masking: 2." in text
    assert "| paragraph | 1 |" in text and "| window | 2 |" in text  # cases by source
    assert "| 2000s | 1 |" in text and "| 2020s | 2 |" in text  # cases by decade
    assert "| 1990s | 4 |" in text  # Gold Judgments by decade, once per case
    assert "| string | 4 |" in text  # Gold Judgments by resolution method
    assert "| born_digital | 3 |" in text
    assert "(`para 1159, per Sikri CJ`): 1." in text
    assert "RAMESH KUMAR versus STATE OF PUNJAB" in text and "[CITATION]" in text  # the sample case
    assert "Before the first numbered paragraph (headnote, `Case Law Reference` lists) | 1 |" in text
    assert "Cited Judgments without text (one per paragraph and Judgment" in text
    assert "| 2000s | 1 |" in text.split("by decade of the Cited Judgment:")[1]


def test_two_runs_on_one_snapshot_give_the_same_file(conn, home, tmp_path):
    first = _report(conn, home, tmp_path).read_text()

    assert _report(conn, home, tmp_path).read_text() == first


def _window_home(conn, tmp_path, path: str, text: str) -> Path:
    home = _corpus(
        conn,
        tmp_path,
        {path: text, X: PLAIN, Y: PLAIN},
        CITED,
        own={path: dict(decision_date=dt.date(2020, 1, 1)), X: OWN[X], Y: OWN[Y]},
    )
    cite(conn, data_home=home)
    build_chunks(conn, data_home=home)
    return home


def _windows(conn, path: str):
    return conn.execute(
        "SELECT query, gold, window_start, window_end FROM masked_cases"
        " WHERE citing_path = %s AND source = 'window' ORDER BY window_start",
        [path],
    ).fetchall()


def test_a_citation_span_cut_by_a_window_edge_is_masked_in_both_windows(conn, tmp_path):
    path = "2099_1_3_20"
    start = "The Judgment of the Court was delivered by Y, J.\n"
    x, y = "[2013] 6 SCR 453", "[2022] 9 SCR 100"
    # `_windows` cuts a sentence longer than 400 words every 400 words. Put the first citation
    # across words 398-401, so its span ends in window 1 and starts in window 2.
    before = 400 - len(start.split()) - 2
    text = f"{start}{'word ' * before}{x} {'word ' * 40}{y} end."
    home = _window_home(conn, tmp_path, path, text)

    mask_cases(conn, data_home=home)

    first, second = _windows(conn, path)
    assert sorted(first[1]) == [X] and sorted(second[1]) == [Y]
    assert first[0].rstrip().endswith("[CITATION]") and "[2013]" not in first[0]
    # The rest of the span opens window 2: it is masked there, but its Judgment is not Gold there.
    assert second[0].startswith("[CITATION]")
    assert "SCR" not in second[0] and "453" not in second[0] and "100" not in second[0]


def test_window_cases_start_after_the_judgment_start_line(conn, tmp_path):
    path = "2099_1_4_20"
    x, y = "[2013] 6 SCR 453", "[2022] 9 SCR 100"
    headnote = " ".join(["headnote"] * 500) + f" {x}\nThe headnote ends here.\n"
    start = "The Judgment of the Court was delivered by Y, J.\n"
    body = " ".join(["bodyword"] * 500) + f" {y} end."
    home = _window_home(conn, tmp_path, path, headnote + start + body)

    report = mask_cases(conn, data_home=home)

    rows = _windows(conn, path)
    assert len(rows) == 1  # the headnote window and the window holding the start line give none
    _, gold, window_start, _ = rows[0]
    assert sorted(gold) == [Y]
    assert window_start > 0  # a body window, not the headnote at offset 0
    assert report.before_start_line >= 1  # the headnote Citation is counted
    assert report.unnumbered_with_start == 1 and report.unnumbered_without_start == 0
    assert "6 SCR" not in rows[0][0]
