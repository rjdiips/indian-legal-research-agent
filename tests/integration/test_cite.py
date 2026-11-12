"""End to end: `cite` on a fixture corpus in Postgres (spec Seam 2). Hand-written cleaned texts cite
cases that are in the metadata but have no text, so each Resolution rule can be shown working."""

import datetime as dt
import hashlib
from pathlib import Path

import pytest

from indian_sc_judgments_mcp.citations import EXTRACTOR_VERSION
from indian_sc_judgments_mcp.citations.run import cite
from indian_sc_judgments_mcp.corpus.extract import Extracted, raw_text_path
from indian_sc_judgments_mcp.corpus.loader import Judgment
from indian_sc_judgments_mcp.corpus.raw_text import TextQuality
from indian_sc_judgments_mcp.corpus.snapshot import Snapshot
from indian_sc_judgments_mcp.corpus.structure import clean_text_path
from legal_agent.clean import clean_texts
from legal_agent.db.corpus import save_raw_text, save_snapshot, upsert_judgments
from legal_agent.db.migrate import MIGRATIONS_DIR, migrate

pytestmark = pytest.mark.integration

CITING = "2099_1_1_10"
BROKEN = "2099_1_20_30"
TEXT = (
    "A v. B\nThe Judgment of the Court was delivered by X, J.\n"
    "1. In Antrix v. Devas [2013] 6 SCR 453 the point was settled.\n"
    "2. So too 2022 INSC 853, and Gurdip Singh Uban [2000] 2 Suppl. SCR 496.\n"
    "3. An old case, 1963 SCR 1, and another, [1964] SCR 831.\n"
    "4. A case not in the metadata: [1990] 1 SCR 99.\n"
    "5. Others: (2014) 11 SCC 560, para 12, per Sikri CJ; AIR 1931 All 429;"
    " our own [2099] 1 SCR 5, 2099 INSC 7.\n"
    "6. Parallel citations: (1996) 4 SCC 208 : 1996 (3) SCR 532; [1990] 1 SCR 99 = AIR 1990 SC 5;"
    " AIR 1964 SC 1810 : [1964] SCR 831.\n"
)
# Cited cases: metadata only, no text.
CITED = {
    "2013_6_453_474": dict(citation="[2013] 6 S.C.R. 453", case_id="2013 INSC 400"),
    "2022_9_100_120": dict(citation="[2022] 9 S.C.R. 100", case_id="2022 INSC 853", nc_display="2022INSC853"),
    "S_2000_2_496_522": dict(citation="[2000] SUPP. 2 S.C.R. 496", case_id=""),
    "1963_2_1_20": dict(citation="[1963] 2 S.C.R. 1", case_id=""),
    "1964_1_831_840": dict(citation="[1964] 1 S.C.R. 831", case_id=""),
    "1964_3_831_850": dict(citation="[1964] 3 S.C.R. 831", case_id=""),
    "1996_3_532_540": dict(citation="[1996] 3 S.C.R. 532", case_id=""),
}


def _judgment(path: str, snapshot_id: str, **values) -> Judgment:
    fields = dict.fromkeys(
        ["title", "petitioner", "respondent", "description", "judge", "author_judge", "citation", "case_id",
         "cnr", "disposal_nature", "court", "available_languages", "nc_display", "scraped_at"],
    )  # fmt: skip
    return Judgment(
        path=path, decision_date=dt.date(2000, 1, 1), reporter_year=2099,
        snapshot_id=snapshot_id, source_uri="fixture", **{**fields, **values},
    )  # fmt: skip


@pytest.fixture
def home(conn, tmp_path) -> Path:
    """Two cleaned Judgments (one whose cleaned file is later broken) and the cited cases' metadata."""
    migrate(conn, MIGRATIONS_DIR)
    snapshot = Snapshot.from_listing([])
    save_snapshot(conn, snapshot, {})
    judgments = [_judgment(p, snapshot.snapshot_id, **v) for p, v in CITED.items()]
    upsert_judgments(
        conn,
        [
            *judgments,
            _judgment(CITING, snapshot.snapshot_id, case_id="2099 INSC 7"),
            _judgment(BROKEN, snapshot.snapshot_id),
        ],
    )
    for path in (CITING, BROKEN):
        dest = raw_text_path(tmp_path, path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(TEXT, encoding="utf-8")
        sha = hashlib.sha256(dest.read_bytes()).hexdigest()
        save_raw_text(conn, Extracted(path, sha, TextQuality.BORN_DIGITAL, 1, 0, dest), snapshot.snapshot_id)
    clean_texts(conn, data_home=tmp_path)
    return tmp_path


def _citations(conn, path=CITING):
    return conn.execute(
        "SELECT raw, category, cited_path, method, candidates, opinion, paragraph, char_start, char_end,"
        " snapshot_id, extractor_version, cited_paragraph, cited_author, parallel_group"
        " FROM citations WHERE citing_path = %s ORDER BY char_start",
        [path],
    ).fetchall()


def test_each_citation_is_saved_with_its_place_and_resolved_by_string(conn, home):
    cite(conn, data_home=home)

    rows = [r for r in _citations(conn) if r[6] < 6]
    text = clean_text_path(home, CITING).read_text(encoding="utf-8")
    assert [(r[0], r[1], r[2], r[3], r[4], r[6]) for r in rows] == [
        ("[2013] 6 SCR 453", "supreme_court", "2013_6_453_474", "string", 1, 1),
        ("2022 INSC 853", "supreme_court", "2022_9_100_120", "string", 1, 2),  # INSC against case_id
        ("[2000] 2 Suppl. SCR 496", "supreme_court", "S_2000_2_496_522", "string", 1, 2),
        ("1963 SCR 1", "supreme_court", "1963_2_1_20", "string", 1, 3),  # no volume, unique year and page
        ("[1964] SCR 831", "supreme_court", None, None, 2, 3),  # no volume, two Judgments: Ambiguous
        ("[1990] 1 SCR 99", "supreme_court", None, None, None, 4),  # matches nothing: Unresolved
        ("(2014) 11 SCC 560", "supreme_court", None, None, None, 5),  # not resolved by `string`
        ("AIR 1931 All 429", "high_court", None, None, None, 5),  # never resolved
    ]  # the Judgment's own SCR and INSC strings are left out
    assert all(text[r[7] : r[8]] == r[0] and r[5] == 1 for r in rows)
    assert [(r[11], r[12]) for r in rows if r[11] or r[12]] == [("para 12", "per Sikri CJ")]


def test_a_string_chained_to_a_string_resolved_string_resolves_by_parallel(conn, home):
    cite(conn, data_home=home)

    rows = [r for r in _citations(conn) if r[6] == 6]
    assert [(r[0], r[2], r[3], r[4]) for r in rows] == [
        ("(1996) 4 SCC 208", "1996_3_532_540", "parallel", 1),
        ("1996 (3) SCR 532", "1996_3_532_540", "string", 1),  # `string` comes first and keeps its method
        ("[1990] 1 SCR 99", None, None, None),  # no string in this group resolves: all stay Unresolved
        ("AIR 1990 SC 5", None, None, None),
        ("AIR 1964 SC 1810", None, None, None),  # its only partner is Ambiguous
        ("[1964] SCR 831", None, None, 2),
    ]
    groups = [r[13] for r in rows]
    assert groups[0] == groups[1] != groups[2] == groups[3] != groups[4] == groups[5]


def test_each_row_records_its_snapshot_and_extractor_version(conn, home):
    cite(conn, data_home=home)

    (snapshot_id,) = conn.execute(
        "SELECT clean_snapshot_id FROM judgments WHERE path = %s", [CITING]
    ).fetchone()
    assert {(r[9], r[10]) for r in _citations(conn)} == {(snapshot_id, EXTRACTOR_VERSION)}


def test_a_judgment_that_fails_to_parse_is_reported_and_skipped(conn, home):
    clean_text_path(home, BROKEN).write_text("edited by hand", encoding="utf-8")

    report = cite(conn, data_home=home)

    assert list(report.errors) == [BROKEN]
    assert "changed" in report.errors[BROKEN]
    assert _citations(conn, BROKEN) == []
    assert len(_citations(conn)) == 14
    assert report.counts["judgments"] == 1


def test_a_rerun_gives_identical_rows(conn, home):
    cite(conn, data_home=home)
    first = _citations(conn), _citations(conn, BROKEN)

    cite(conn, data_home=home)

    assert (_citations(conn), _citations(conn, BROKEN)) == first


OTHER = "2099_1_40_50"


def _add_cleaned(conn, home: Path, path: str, text: str) -> None:
    """One more cleaned Judgment, in the same Snapshot as the fixture."""
    (snapshot_id,) = conn.execute("SELECT snapshot_id FROM judgments WHERE path = %s", [CITING]).fetchone()
    upsert_judgments(conn, [_judgment(path, snapshot_id)])
    dest = raw_text_path(home, path)
    dest.write_text(text, encoding="utf-8")
    sha = hashlib.sha256(dest.read_bytes()).hexdigest()
    save_raw_text(conn, Extracted(path, sha, TextQuality.BORN_DIGITAL, 1, 0, dest), snapshot_id)
    clean_texts(conn, data_home=home)


def test_a_standalone_scc_string_resolves_by_crosswalk_from_a_chain_in_another_judgment(conn, home):
    # CITING chains `(1996) 4 SCC 208 : 1996 (3) SCR 532`; OTHER cites the SCC string alone.
    _add_cleaned(conn, home, OTHER, "C v. D\nJUDGMENT\n1. As held in (1996) 4 SCC 208, the appeal fails.\n")

    report = cite(conn, data_home=home)

    assert [(r[0], r[2], r[3], r[4]) for r in _citations(conn, OTHER)] == [
        ("(1996) 4 SCC 208", "1996_3_532_540", "crosswalk", 1),
    ]
    # In its own chain the string keeps `parallel`: `crosswalk` is tried only after `parallel`.
    chained = [(r[0], r[2], r[3]) for r in _citations(conn)]
    assert ("(1996) 4 SCC 208", "1996_3_532_540", "parallel") in chained
    assert report.counts["crosswalk"] == 1


def test_a_string_that_two_chains_map_to_different_judgments_is_dropped_and_counted(conn, home):
    _add_cleaned(
        conn, home, OTHER,
        "C v. D\nJUDGMENT\n1. See (2001) 1 SCC 10 : [2013] 6 SCR 453, and (2001) 1 SCC 10 = 1963 SCR 1."
        "\n2. Later (2001) 1 SCC 10 alone.\n",
    )  # fmt: skip

    report = cite(conn, data_home=home)

    assert conn.execute("SELECT canon FROM crosswalk ORDER BY canon").fetchall() == [("[1996] 4 SCC 208",)]
    assert report.counts["crosswalk_dropped"] == 1
    assert [(r[0], r[3]) for r in _citations(conn, OTHER) if r[6] == 2] == [("(2001) 1 SCC 10", None)]


def test_each_run_rebuilds_the_crosswalk_in_full(conn, home):
    cite(conn, data_home=home)
    conn.execute(
        "INSERT INTO crosswalk SELECT '[1990] 1 SCC 1', path, 1, snapshot_id FROM judgments WHERE path = %s",
        [CITING],
    )

    cite(conn, data_home=home)

    (snapshot_id,) = conn.execute(
        "SELECT clean_snapshot_id FROM judgments WHERE path = %s", [CITING]
    ).fetchone()
    # The chain is in CITING and in BROKEN, which holds the same text: two chains agree.
    assert conn.execute("SELECT * FROM crosswalk").fetchall() == [
        ("[1996] 4 SCC 208", "1996_3_532_540", 2, snapshot_id),
    ]
