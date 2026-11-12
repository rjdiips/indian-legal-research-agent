"""End to end: `cite` on a fixture corpus in Postgres (spec Seam 2). Hand-written cleaned texts cite
cases that are in the metadata but have no text, so each Resolution rule can be shown working."""

import datetime as dt
import hashlib
from pathlib import Path

import pytest

from indian_sc_judgments_mcp.citations import EXTRACTOR_VERSION
from indian_sc_judgments_mcp.citations import run as run_module
from indian_sc_judgments_mcp.citations.report import write_report, write_treatment_report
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
        path=path, reporter_year=2099, snapshot_id=snapshot_id, source_uri="fixture",
        **{**fields, "decision_date": dt.date(2000, 1, 1), **values},
    )  # fmt: skip


def _corpus(conn, home: Path, texts: dict[str, str], cited: dict[str, dict], own=None) -> Path:
    """Cleaned Judgments with the given texts (`own` adds to their metadata), and the cited cases'
    metadata (no text)."""
    migrate(conn, MIGRATIONS_DIR)
    snapshot = Snapshot.from_listing([])
    save_snapshot(conn, snapshot, {})
    judgments = [_judgment(p, snapshot.snapshot_id, **v) for p, v in cited.items()]
    upsert_judgments(
        conn, [*judgments, *(_judgment(p, snapshot.snapshot_id, **(own or {}).get(p, {})) for p in texts)]
    )
    for path, text in texts.items():
        dest = raw_text_path(home, path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(text, encoding="utf-8")
        sha = hashlib.sha256(dest.read_bytes()).hexdigest()
        save_raw_text(conn, Extracted(path, sha, TextQuality.BORN_DIGITAL, 1, 0, dest), snapshot.snapshot_id)
    clean_texts(conn, data_home=home)
    return home


@pytest.fixture
def home(conn, tmp_path) -> Path:
    """Two cleaned Judgments (one whose cleaned file is later broken) and the cited cases' metadata."""
    return _corpus(
        conn, tmp_path, {CITING: TEXT, BROKEN: TEXT}, CITED, own={CITING: dict(case_id="2099 INSC 7")}
    )


def _citations(conn, path=CITING, *, strings_only=False):
    return conn.execute(
        "SELECT raw, category, cited_path, method, candidates, opinion, paragraph, char_start, char_end,"
        " snapshot_id, extractor_version, case_name, cited_paragraph, cited_author, parallel_group"
        " FROM citations WHERE citing_path = %s"
        + (" AND reporter IS NOT NULL" if strings_only else "")
        + " ORDER BY char_start",
        [path],
    ).fetchall()


def test_each_citation_is_saved_with_its_place_and_resolved_by_string(conn, home):
    cite(conn, data_home=home)

    rows = [r for r in _citations(conn, strings_only=True) if r[6] < 6]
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
    assert [(r[12], r[13]) for r in rows if r[12] or r[13]] == [("para 12", "per Sikri CJ")]


def test_a_string_chained_to_a_string_resolved_string_resolves_by_parallel(conn, home):
    cite(conn, data_home=home)

    rows = [r for r in _citations(conn, strings_only=True) if r[6] == 6]
    assert [(r[0], r[2], r[3], r[4]) for r in rows] == [
        ("(1996) 4 SCC 208", "1996_3_532_540", "parallel", 1),
        ("1996 (3) SCR 532", "1996_3_532_540", "string", 1),  # `string` comes first and keeps its method
        ("[1990] 1 SCR 99", None, None, None),  # no string in this group resolves: all stay Unresolved
        ("AIR 1990 SC 5", None, None, None),
        ("AIR 1964 SC 1810", None, None, None),  # its only partner is Ambiguous
        ("[1964] SCR 831", None, None, 2),
    ]
    groups = [r[14] for r in rows]
    assert groups[0] == groups[1] != groups[2] == groups[3] != groups[4] == groups[5]


def test_each_row_records_its_snapshot_and_extractor_version(conn, home):
    cite(conn, data_home=home)

    (snapshot_id,) = conn.execute(
        "SELECT clean_snapshot_id FROM judgments WHERE path = %s", [CITING]
    ).fetchone()
    assert {(r[9], r[10]) for r in _citations(conn)} == {(snapshot_id, EXTRACTOR_VERSION)}


@pytest.mark.parametrize("workers", [1, 2])  # with 2, a worker process finds the error and returns it
def test_a_judgment_that_fails_to_parse_is_reported_and_skipped(conn, home, workers):
    clean_text_path(home, BROKEN).write_text("edited by hand", encoding="utf-8")

    report = cite(conn, data_home=home, workers=workers)

    assert list(report.errors) == [BROKEN]
    assert "changed" in report.errors[BROKEN]
    assert _citations(conn, BROKEN) == []
    assert len(_citations(conn, strings_only=True)) == 14
    assert report.counts["judgments"] == 1


def test_a_rerun_gives_identical_rows(conn, home):
    cite(conn, data_home=home)
    first = _citations(conn), _citations(conn, BROKEN)

    cite(conn, data_home=home)

    assert (_citations(conn), _citations(conn, BROKEN)) == first


# The Citing Judgment is decided on 1 January 2000 (`_judgment`).
NAMES_TEXT = (
    "A v. B\nThe Judgment of the Court was delivered by X, J.\n"
    "1. In Ram Singh v. State of Punjab the point was settled.\n"
    "2. Mohan Lal v. Union of India came later.\n"
    "3. Sita Devi v. State of Bihar is a name two cases share.\n"
    "4. Gopal Das v. Hari Ram [1990] 1 SCR 99 = AIR 1990 SC 5 is not in metadata under those strings.\n"
    "5. Antrix Corporation v. Devas Multimedia [2013] 6 SCR 453 resolves by its string.\n"
)
NAMES_CITED = {
    "1990_1_10_20": dict(petitioner="RAM SINGH", respondent="STATE OF PUNJAB",
                         decision_date=dt.date(1990, 1, 1)),
    "2005_1_10_20": dict(title="MOHAN LAL versus UNION OF INDIA", decision_date=dt.date(2005, 1, 1)),
    "1980_1_10_20": dict(title="SITA DEVI versus STATE OF BIHAR", decision_date=dt.date(1980, 1, 1)),
    "1985_1_10_20": dict(title="SMT. SITA DEVI versus THE STATE OF BIHAR", decision_date=dt.date(1985, 1, 1)),
    "1991_1_10_20": dict(title="GOPAL DAS versus HARI RAM & ORS.", decision_date=dt.date(1991, 1, 1)),
    "2013_6_453_474": dict(citation="[2013] 6 S.C.R. 453", decision_date=dt.date(2013, 1, 1)),
    # Same parties as the string's case name, but the string already resolved to another Judgment.
    "1999_1_10_20": dict(title="ANTRIX CORPORATION LTD. versus DEVAS MULTIMEDIA P. LTD.",
                         decision_date=dt.date(1999, 1, 1)),
}  # fmt: skip


def test_case_names_resolve_by_name_after_string(conn, tmp_path):
    home = _corpus(conn, tmp_path, {CITING: NAMES_TEXT}, NAMES_CITED)

    cite(conn, data_home=home)

    assert [(r[0], r[11], r[2], r[3], r[4]) for r in _citations(conn)] == [
        ("Ram Singh v. State of Punjab", "Ram Singh v. State of Punjab", "1990_1_10_20", "name", 1),
        # The only match was decided after the Citing Judgment: Unresolved.
        ("Mohan Lal v. Union of India", "Mohan Lal v. Union of India", None, None, None),
        # Two titles match: an Ambiguous citation, never linked.
        ("Sita Devi v. State of Bihar", "Sita Devi v. State of Bihar", None, None, 2),
        ("Gopal Das v. Hari Ram", "Gopal Das v. Hari Ram", "1991_1_10_20", "name", 1),
        # A string that matches nothing still links by the case name written before it.
        ("[1990] 1 SCR 99", "Gopal Das v. Hari Ram", "1991_1_10_20", "name", 1),
        # A later string of the same Parallel citation group takes the same case name.
        ("AIR 1990 SC 5", "Gopal Das v. Hari Ram", "1991_1_10_20", "name", 1),
        ("Antrix Corporation v. Devas Multimedia", "Antrix Corporation v. Devas Multimedia", "1999_1_10_20",
         "name", 1),
        # Resolved by `string` first, so it keeps that method.
        ("[2013] 6 SCR 453", "Antrix Corporation v. Devas Multimedia", "2013_6_453_474", "string", 1),
    ]  # fmt: skip


OTHER = "2099_1_40_50"


def _with_other(conn, tmp_path, text: str) -> Path:
    """The fixture corpus plus OTHER, a third cleaned Judgment with the given text."""
    return _corpus(
        conn, tmp_path, {CITING: TEXT, BROKEN: TEXT, OTHER: text}, CITED,
        own={CITING: dict(case_id="2099 INSC 7")},
    )  # fmt: skip


def test_a_standalone_scc_string_resolves_by_crosswalk_from_a_chain_in_another_judgment(conn, tmp_path):
    # CITING chains `(1996) 4 SCC 208 : 1996 (3) SCR 532`; OTHER cites the SCC string alone.
    home = _with_other(conn, tmp_path, "JUDGMENT\n1. As held in (1996) 4 SCC 208, the appeal fails.\n")

    report = cite(conn, data_home=home)

    assert [(r[0], r[2], r[3], r[4]) for r in _citations(conn, OTHER, strings_only=True)] == [
        ("(1996) 4 SCC 208", "1996_3_532_540", "crosswalk", 1),
    ]
    # In its own chain the string keeps `parallel`: `crosswalk` is tried only after `parallel`.
    chained = [(r[0], r[2], r[3]) for r in _citations(conn)]
    assert ("(1996) 4 SCC 208", "1996_3_532_540", "parallel") in chained
    assert report.counts["crosswalk"] == 1


def test_a_string_that_two_chains_map_to_different_judgments_is_dropped_and_counted(conn, tmp_path):
    home = _with_other(
        conn, tmp_path,
        "JUDGMENT\n1. See (2001) 1 SCC 10 : [2013] 6 SCR 453, and (2001) 1 SCC 10 = 1963 SCR 1."
        "\n2. Later (2001) 1 SCC 10 alone.\n",
    )  # fmt: skip

    report = cite(conn, data_home=home)

    assert conn.execute("SELECT canon FROM crosswalk ORDER BY canon").fetchall() == [("[1996] 4 SCC 208",)]
    assert report.counts["crosswalk_dropped"] == 1
    rows = _citations(conn, OTHER, strings_only=True)
    assert [(r[0], r[3]) for r in rows if r[6] == 2] == [("(2001) 1 SCC 10", None)]


def _newer_snapshot(conn, path: str) -> str:
    """Move `path` to a Snapshot fetched a day later, whose id sorts first, and return its id."""
    newer = "0" * 64  # only the fetch time makes it the newest
    conn.execute(
        "INSERT INTO snapshots (snapshot_id, fetched_at, manifest)"
        " VALUES (%s, now() + interval '1 day', '{}')",
        [newer],
    )
    conn.execute("UPDATE judgments SET clean_snapshot_id = %s WHERE path = %s", [newer, path])
    return newer


def test_a_crosswalk_entry_takes_the_newest_snapshot_by_fetch_time(conn, home):
    newer = _newer_snapshot(conn, BROKEN)  # BROKEN holds the same chain as CITING

    cite(conn, data_home=home)

    assert conn.execute("SELECT snapshot_id FROM crosswalk").fetchall() == [(newer,)]


def test_an_insc_string_resolves_against_an_nc_display_written_with_spaces(conn, tmp_path):
    cited = {"2022_9_200_220": dict(citation="[2022] 9 S.C.R. 200", case_id="", nc_display="2022 INSC 900")}
    home = _corpus(
        conn, tmp_path, {CITING: "JUDGMENT\n1. As held in 2022 INSC 900, the appeal fails.\n"}, cited
    )

    cite(conn, data_home=home)

    assert [(r[0], r[2], r[3], r[4]) for r in _citations(conn)] == [
        ("2022 INSC 900", "2022_9_200_220", "string", 1),
    ]


def test_a_string_ambiguous_by_string_resolves_by_its_case_name(conn, tmp_path):
    cited = {
        "1964_1_831_840": dict(citation="[1964] 1 S.C.R. 831", title="KESAV RAO versus MOHAN DAS",
                               decision_date=dt.date(1964, 1, 1)),
        "1964_3_831_850": dict(citation="[1964] 3 S.C.R. 831", title="GOPAL DAS versus HARI RAM",
                               decision_date=dt.date(1964, 2, 1)),
    }  # fmt: skip
    home = _corpus(
        conn,
        tmp_path,
        {CITING: "JUDGMENT\n1. In Kesav Rao v. Mohan Das [1964] SCR 831 it was held.\n"},
        cited,
    )

    cite(conn, data_home=home)

    # Two Judgments match the string, one matches the name: linked by `name`, and one candidate now.
    assert [(r[0], r[2], r[3], r[4]) for r in _citations(conn)] == [
        ("Kesav Rao v. Mohan Das", "1964_1_831_840", "name", 1),
        ("[1964] SCR 831", "1964_1_831_840", "name", 1),
    ]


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


SUPRA_TEXT = (
    "A v. B\nThe Judgment of the Court was delivered by X, J.\n"
    "1. In Antrix Corporation v. Devas Multimedia (2014) 11 SCC 560 : [2013] 6 SCR 453 it was held.\n"
    "2. Pricol Limited v. Johnson Controls (2014) 14 SCALE 74 is not in metadata.\n"
    "3. Ram Singh v. Mohan Lal is one case; Ram Singh v. Gopal Das is another.\n"
    "4. In Antrix (supra) and in Pricol Limited (supra), and in Ram Singh (supra), and in Datar (supra).\n"
    "5. Antrix Corporation was followed.\n"
)


def test_supra_mentions_and_short_names_take_the_resolution_of_the_earlier_citation(conn, tmp_path):
    home = _corpus(conn, tmp_path, {CITING: SUPRA_TEXT}, {"2013_6_453_474": CITED["2013_6_453_474"]})

    cite(conn, data_home=home)

    rows = conn.execute(
        "SELECT c.raw, c.cited_path, c.method, c.candidates, e.raw FROM citations c"
        " LEFT JOIN citations e ON e.id = c.refers_to"
        " WHERE c.citing_path = %s AND c.char_start > %s ORDER BY c.char_start",
        [CITING, SUPRA_TEXT.index("4. In")],
    ).fetchall()
    assert rows == [
        ("Antrix (supra)", "2013_6_453_474", "supra", 1, "(2014) 11 SCC 560"),
        # The earlier Citation is Unresolved: so is the mention, but it keeps its link.
        ("Pricol Limited (supra)", None, None, None, "(2014) 14 SCALE 74"),
        ("Ram Singh (supra)", None, None, 2, None),  # two earlier cases: Ambiguous
        ("Datar (supra)", None, None, None, None),  # no earlier case: never searched in the corpus
        ("Antrix Corporation", "2013_6_453_474", "short_name", 1, "(2014) 11 SCC 560"),
    ]


def test_the_resolution_report_measures_the_run_by_method_category_decade_and_mention(conn, tmp_path):
    home = _corpus(conn, tmp_path / "home", {CITING: SUPRA_TEXT, BROKEN: SUPRA_TEXT},
                   {"2013_6_453_474": CITED["2013_6_453_474"]})  # fmt: skip
    clean_text_path(home, BROKEN).write_text("edited by hand", encoding="utf-8")
    (snapshot_id,) = conn.execute("SELECT snapshot_id FROM snapshots").fetchone()

    path = write_report(conn, cite(conn, data_home=home), tmp_path / "reports")

    assert path == tmp_path / "reports" / f"citations-{snapshot_id[:12]}.md"
    report = path.read_text()
    assert f"Snapshot `{snapshot_id}`" in report
    # SUPRA_TEXT: 4 case names, 3 strings (SCC, SCR, SCALE), 4 Supra mentions, 1 Short name. Resolved:
    # the SCR string, its parallel SCC string, "Antrix (supra)" and "Antrix Corporation".
    for row in [
        "| Judgments parsed | 1 |",
        "| Judgments with a parse error | 1 |",
        "| Citations | 12 |",
        "| Resolved | 4 (33.3%) |",
        "| Ambiguous citations | 1 |",  # "Ram Singh (supra)"
        "| Crosswalk entries | 1 |",
        "| Crosswalk conflicts dropped | 0 |",
        # By Citation category.
        "| supreme_court | 3 | 2 | 66.7% |",
        "| unknown | 9 | 2 | 22.2% |",
        "| all | 12 | 4 | 33.3% |",
        # By method: supreme_court alone, then all categories.
        "| string | 1 (33.3%) | 1 (8.3%) |",
        "| parallel | 1 (33.3%) | 1 (8.3%) |",
        "| supra | 0 (0.0%) | 1 (8.3%) |",
        "| short_name | 0 (0.0%) | 1 (8.3%) |",
        "| Unresolved | 1 (33.3%) | 8 (66.7%) |",
        # By decade of the Citing Judgment's Decision date (1 January 2000).
        "| 2000s | 3 | 66.7% | 12 | 33.3% |",
        # Supra mentions and Short names.
        "| Supra mention | 4 | 33.3% | 1 |",
        "| Short name | 1 | 8.3% | 1 |",
    ]:
        assert row in report, row
    assert f"`{BROKEN}`" in report.split("## Parse errors")[1]
    assert "5 of 373" in report  # the known OCR limit of string matches


TREATMENT_TEXT = (
    "A v. B\nThe Judgment of the Court was delivered by X, J.\n"
    "1. In Antrix Corporation v. Devas Multimedia [2013] 6 SCR 453 the point was settled.\n"
    "2. Pricol Limited v. Johnson Controls (2014) 14 SCALE 74 is not in metadata.\n"
    "3. Accordingly, we overrule Antrix Corporation (supra).\n"
    "4. We follow Pricol Limited (supra).\n"
    "5. We overrule both Antrix Corporation (supra) and Pricol Limited (supra).\n"
)


def _treatments(conn):
    return conn.execute(
        "SELECT c.raw, t.label, t.source, t.probability, t.version, t.char_start, t.char_end"
        " FROM treatments t JOIN citations c ON c.id = t.citation_id ORDER BY c.char_start"
    ).fetchall()


def test_every_resolved_citation_gets_exactly_one_pattern_treatment(conn, tmp_path):
    home = _corpus(conn, tmp_path, {CITING: TREATMENT_TEXT}, {"2013_6_453_474": CITED["2013_6_453_474"]})

    report = cite(conn, data_home=home)

    sentence = "Accordingly, we overrule Antrix Corporation (supra)."
    at = clean_text_path(home, CITING).read_text(encoding="utf-8").index(sentence)
    assert _treatments(conn) == [
        ("[2013] 6 SCR 453", "neutral", "pattern", None, EXTRACTOR_VERSION, None, None),
        (
            "Antrix Corporation (supra)",
            "overruled",
            "pattern",
            None,
            EXTRACTOR_VERSION,
            at,
            at + len(sentence),
        ),
        # Two distinct cases in one sentence: a `multi_case` candidate, so no label.
        ("Antrix Corporation (supra)", "neutral", "pattern", None, EXTRACTOR_VERSION, None, None),
    ]  # the Pricol Citations are Unresolved: they get no Treatment, though one has a `followed` sentence
    assert (report.counts["multi_case"], report.counts["treatment_sentences"]) == (1, 3)


def test_a_rerun_rebuilds_the_treatments_with_the_citations(conn, tmp_path):
    home = _corpus(conn, tmp_path, {CITING: TREATMENT_TEXT}, {"2013_6_453_474": CITED["2013_6_453_474"]})
    cite(conn, data_home=home)
    first = _treatments(conn)

    cite(conn, data_home=home)

    assert _treatments(conn) == first
    (orphans,) = conn.execute(
        "SELECT count(*) FROM treatments t JOIN citations c ON c.id = t.citation_id"
        " WHERE c.cited_path IS NULL"
    ).fetchone()
    assert orphans == 0


def test_the_treatment_report_counts_labels_linked_sentences_and_overruled_judgments(conn, tmp_path):
    text = (
        TREATMENT_TEXT + "6. Antrix Corporation (supra) is overruled.\n7. We follow the view taken there.\n"
    )
    home = _corpus(conn, tmp_path / "home", {CITING: text}, {"2013_6_453_474": CITED["2013_6_453_474"]})
    (snapshot_id,) = conn.execute("SELECT snapshot_id FROM snapshots").fetchone()

    path = write_treatment_report(conn, cite(conn, data_home=home), tmp_path / "reports")

    assert path == tmp_path / "reports" / f"treatments-{snapshot_id[:12]}.md"
    report = path.read_text()
    assert f"Snapshot `{snapshot_id}`" in report
    # Resolved Citations: the SCR string (neutral) and the Antrix mentions in paragraphs 3, 5 and 6.
    # Treatment sentences: paragraphs 3 to 7; paragraph 7 names no case.
    for row in [
        "| followed | 0 |",
        "| distinguished | 0 |",
        "| doubted | 0 |",
        "| overruled | 2 |",
        "| neutral | 2 |",
        "| multi_case sentences | 1 |",
        "| Treatment sentences | 5 |",
        "| Linked to a case | 3 (60.0%) |",  # paragraph 4 holds only the Unresolved Pricol mention
        "| Cited Judgments with an `overruled` Treatment | 1 |",
    ]:
        assert row in report, row
    assert "silver labels" in report and "Day 8 audit" in report


def test_both_reports_cover_every_citation_of_the_run_whatever_its_snapshot(conn, tmp_path):
    other = TREATMENT_TEXT.replace("[2013] 6 SCR 453", "1963 SCR 1")
    cited = {p: CITED[p] for p in ("2013_6_453_474", "1963_2_1_20")}
    home = _corpus(conn, tmp_path / "home", {CITING: TREATMENT_TEXT, OTHER: other}, cited)
    (older,) = conn.execute("SELECT snapshot_id FROM snapshots").fetchone()
    newer = _newer_snapshot(conn, OTHER)
    cited_run = cite(conn, data_home=home)

    resolution = write_report(conn, cited_run, tmp_path / "reports").read_text()
    treatment = write_treatment_report(conn, cited_run, tmp_path / "reports").read_text()

    (total,) = conn.execute("SELECT count(*) FROM citations").fetchone()
    assert f"| Citations | {total} |" in resolution
    assert "| Judgments parsed | 2 |" in resolution
    for report in (resolution, treatment):
        assert f"`{older}`" in report and f"`{newer}`" in report
    for row in ["| overruled | 2 |", "| Cited Judgments with an `overruled` Treatment | 2 |"]:
        assert row in treatment, row


def _rows(conn):
    """Every Citation and Treatment column but the ids. A link to a Citation (`refers_to`, `citation_id`)
    shows as that Citation's citing path and start offset, which do not change between runs."""
    place = "(SELECT array[e.citing_path, e.char_start::text] FROM citations e WHERE e.id = {})"
    citations = conn.execute(
        "SELECT citing_path, raw, category, reporter, canon, year, supp, volume, page, method, candidates,"
        " opinion, paragraph, char_start, char_end, parallel_group, case_name, cited_paragraph, cited_author,"
        f" cited_path, snapshot_id, extractor_version, {place.format('c.refers_to')}"
        " FROM citations c ORDER BY citing_path, char_start, char_end"
    ).fetchall()
    treatments = conn.execute(
        f"SELECT {place.format('t.citation_id')}, label, source, probability, version, char_start, char_end"
        " FROM treatments t ORDER BY 1"
    ).fetchall()
    return citations, treatments


def test_one_worker_and_two_workers_give_identical_rows_and_reports(conn, tmp_path, monkeypatch):
    monkeypatch.setattr(run_module, "_BATCH", 1)  # each Judgment in its own batch and transaction
    texts = {CITING: TEXT, BROKEN: TEXT, OTHER: SUPRA_TEXT, "2099_1_60_70": TREATMENT_TEXT}
    home = _corpus(conn, tmp_path / "home", texts, CITED, own={CITING: dict(case_id="2099 INSC 7")})
    clean_text_path(home, BROKEN).write_text("edited by hand", encoding="utf-8")

    def run(workers: int):
        cited = cite(conn, data_home=home, workers=workers)
        reports = tmp_path / f"reports-{workers}"
        return (
            _rows(conn),
            write_report(conn, cited, reports).read_text(),
            write_treatment_report(conn, cited, reports).read_text(),
        )

    one, two = run(1), run(2)

    assert one == two
    (citations, treatments), *_ = one
    assert any(r[-1] for r in citations) and treatments  # links and Treatments were compared


HEADNOTE_TEXT = (
    "JUDGMENT\n"  # with `A v. B` first, the next line is read as part of the title
    "Antrix Corporation v. Devas Multimedia [2013] 6 SCR 453 – overruled.\n"
    "Pricol Limited v. Johnson Controls (2014) 14 SCALE 74; 1963 SCR 1 - relied on.\n"
    "Info Park v. Commissioner (2008) 4 KLT 782 - affirmed.\n"
    "Case Law Reference [2013] 6 SCR 453 overruled Para 1\n"
    "The Judgment of the Court was delivered by X, J.\n"
    "1. We follow Antrix Corporation (supra).\n"
    "2. In 1963 SCR 1 the point was settled.\n"
)
HEADNOTE_CITED = {p: CITED[p] for p in ("2013_6_453_474", "1963_2_1_20")}


def _labelled(conn, home, source):
    """(raw, label, version, label or sentence text) of each Treatment from `source`, in text order."""
    text = clean_text_path(home, CITING).read_text(encoding="utf-8")
    return [
        (raw, label, version, text[start:end] if start is not None else None)
        for raw, label, version, start, end in conn.execute(
            "SELECT c.raw, t.label, t.version, t.char_start, t.char_end FROM treatments t"
            " JOIN citations c ON c.id = t.citation_id WHERE t.source = %s ORDER BY c.char_start",
            [source],
        )
    ]


def test_each_headnote_label_is_one_headnote_treatment_of_each_resolved_case_in_its_list(conn, tmp_path):
    home = _corpus(conn, tmp_path, {CITING: HEADNOTE_TEXT}, HEADNOTE_CITED)

    report = cite(conn, data_home=home)

    assert _labelled(conn, home, "headnote") == [
        # The case's first Resolved Citation: its name is Unresolved, its string resolves.
        ("[2013] 6 SCR 453", "overruled", EXTRACTOR_VERSION, "– overruled"),
        ("1963 SCR 1", "followed", EXTRACTOR_VERSION, "- relied on"),  # Pricol is Unresolved: no row
        ("[2013] 6 SCR 453", "overruled", EXTRACTOR_VERSION, "overruled"),  # the table row
    ]  # "– affirmed" is an appeal outcome: no label
    # The headnote line gives a pattern `neutral`, never a pattern `overruled`.
    assert [r[:2] for r in _labelled(conn, home, "pattern")] == [
        ("[2013] 6 SCR 453", "neutral"),
        ("1963 SCR 1", "neutral"),
        ("[2013] 6 SCR 453", "neutral"),
        ("Antrix Corporation (supra)", "followed"),
        ("1963 SCR 1", "neutral"),
    ]
    assert (report.counts["headnote_unresolved"], report.counts["appeal_outcomes"]) == (1, 1)


def test_a_rerun_rebuilds_the_headnote_treatments_with_the_citations(conn, tmp_path):
    home = _corpus(conn, tmp_path, {CITING: HEADNOTE_TEXT}, HEADNOTE_CITED)
    cite(conn, data_home=home)
    first = _rows(conn)

    cite(conn, data_home=home)

    assert _rows(conn) == first
    assert len(_labelled(conn, home, "headnote")) == 3


def test_the_treatment_report_has_a_separate_headnote_section(conn, tmp_path):
    # OTHER has a headnote label, but its only case is Unresolved, so it has no headnote row.
    unresolved = "JUDGMENT\nPricol Limited v. Johnson Controls (2014) 14 SCALE 74 – relied on.\n"
    home = _corpus(conn, tmp_path / "home", {CITING: HEADNOTE_TEXT, OTHER: unresolved}, HEADNOTE_CITED)

    report = write_treatment_report(conn, cite(conn, data_home=home), tmp_path / "reports").read_text()

    pattern, headnote = report.split("## Headnote labels")
    assert "| overruled | 0 |" in pattern  # headnote labels are not counted as pattern labels
    for row in [
        # Label, Treatments, (Citing, Cited) pairs: the list and the table label one case twice.
        "| overruled | 2 | 1 |",
        "| followed | 1 | 1 |",
        "| distinguished | 0 | 0 |",
        "| Judgments with a headnote label | 2 |",
        "| Cited Judgments with a headnote `overruled` | 1 |",
        "| Appeal outcomes, not labelled | 1 |",
        "| Headnote cases with no Resolved Citation | 2 |",
        # Agreement by pair. Columns: the pair's strongest pattern label, in `LABELS` order.
        "| overruled | 1 | 0 | 0 | 0 | 0 |",  # Antrix: headnote `overruled`, the Court's own `followed`
        "| followed | 0 | 0 | 0 | 0 | 1 |",  # 1963 SCR 1: no pattern label
    ]:
        assert row in headnote, row
    assert "editorial silver labels" in headnote and "does not measure their precision" in headnote
