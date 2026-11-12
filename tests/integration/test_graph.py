"""Graph queries on a fixture corpus in Postgres (spec Seam 2): `get_citations` and `get_treatment`."""

import datetime as dt

import pytest
from test_cite import CITED, _corpus

from indian_sc_judgments_mcp.citations.graph import Place, Treatment, get_citations, get_treatment
from indian_sc_judgments_mcp.citations.run import cite

pytestmark = pytest.mark.integration

ANTRIX, UBAN = "2013_6_453_474", "2022_9_100_120"
EARLY, LATE, UNDATED = "2099_1_1_10", "2099_1_11_20", "2099_1_21_30"
HEAD = "A v. B\nThe Judgment of the Court was delivered by X, J.\n"
TEXTS = {
    EARLY: HEAD + "1. We follow Antrix Corporation v. Devas Multimedia [2013] 6 SCR 453.\n",
    LATE: HEAD
    + "1. In Antrix Corporation v. Devas Multimedia [2013] 6 SCR 453 the point was settled.\n"
    + "2. Accordingly, we overrule Antrix Corporation (supra).\n",
    UNDATED: HEAD + "1. See Antrix Corporation v. Devas Multimedia [2013] 6 SCR 453 and 2022 INSC 853.\n",
}
DATES = {EARLY: dt.date(2015, 1, 1), LATE: dt.date(2020, 1, 1), UNDATED: None}


@pytest.fixture
def home(conn, tmp_path):
    home = _corpus(
        conn,
        tmp_path,
        TEXTS,
        {ANTRIX: CITED[ANTRIX], UBAN: CITED[UBAN]},
        own={p: dict(decision_date=d) for p, d in DATES.items()},
    )
    cite(conn, data_home=home)
    return home


def _at(home, path, text):
    start = (home / "text" / "clean" / f"{path}.txt").read_text(encoding="utf-8").index(text)
    return start, start + len(text)


def test_out_lists_the_cited_cases_grouped_with_each_citations_place_and_method(conn, home):
    result = get_citations(conn, LATE, "out")

    assert [(g.path, g.decision_date) for g in result.judgments] == [(ANTRIX, dt.date(2000, 1, 1))]
    assert result.judgments[0].citations == (
        Place("[2013] 6 SCR 453", 1, 1, *_at(home, LATE, "[2013] 6 SCR 453"), "string"),
        Place("Antrix Corporation (supra)", 1, 2, *_at(home, LATE, "Antrix Corporation (supra)"), "supra"),
    )  # two Citations of one case: one Judgment
    assert result.undated == 0


def test_in_lists_the_citing_judgments_grouped_by_judgment(conn, home):
    result = get_citations(conn, ANTRIX, "in")

    assert [(g.path, g.decision_date, len(g.citations)) for g in result.judgments] == [
        (EARLY, dt.date(2015, 1, 1), 1),
        (LATE, dt.date(2020, 1, 1), 2),
        (UNDATED, None, 1),
    ]  # no `as_of_date`: every Citing Judgment counts


@pytest.mark.parametrize(
    ("as_of_date", "citing"),
    [
        (dt.date(2014, 12, 31), []),  # before every Citing Judgment
        (dt.date(2015, 1, 1), [EARLY]),  # on its Decision date: included
        (dt.date(2030, 1, 1), [EARLY, LATE]),
    ],
)
def test_in_counts_only_citing_judgments_decided_on_or_before_the_date(conn, home, as_of_date, citing):
    result = get_citations(conn, ANTRIX, "in", as_of_date)

    assert [g.path for g in result.judgments] == citing
    assert result.undated == 1  # the Citing Judgment with no Decision date: left out and counted


def test_out_from_a_judgment_decided_after_the_date_is_empty(conn, home):
    assert get_citations(conn, LATE, "out", dt.date(2019, 12, 31)).judgments == ()
    assert len(get_citations(conn, LATE, "out", dt.date(2020, 1, 1)).judgments) == 1


def test_treatment_lists_each_citing_judgments_treatments_with_label_source_and_sentence(conn, home):
    result = get_treatment(conn, ANTRIX, data_home=home)

    follow = "We follow Antrix Corporation v. Devas Multimedia [2013] 6 SCR 453."
    overrule = "Accordingly, we overrule Antrix Corporation (supra)."
    assert [(g.path, g.decision_date, g.treatments) for g in result.judgments] == [
        (EARLY, dt.date(2015, 1, 1), (Treatment("followed", "pattern", follow, "[2013] 6 SCR 453"),)),
        (
            LATE,
            dt.date(2020, 1, 1),
            (
                Treatment("neutral", "pattern", None, "[2013] 6 SCR 453"),
                Treatment("overruled", "pattern", overrule, "Antrix Corporation (supra)"),
            ),
        ),
        (UNDATED, None, (Treatment("neutral", "pattern", None, "[2013] 6 SCR 453"),)),
    ]
    assert (result.unknown, result.undated) == (False, 0)


@pytest.mark.parametrize(
    ("as_of_date", "citing", "unknown"),
    [
        (dt.date(2014, 12, 31), [], True),
        (dt.date(2015, 1, 1), [EARLY], False),
        (dt.date(2030, 1, 1), [EARLY, LATE], False),
    ],
)
def test_treatment_counts_only_citing_judgments_decided_on_or_before_the_date(
    conn, home, as_of_date, citing, unknown
):
    result = get_treatment(conn, ANTRIX, as_of_date, data_home=home)

    assert ([g.path for g in result.judgments], result.unknown, result.undated) == (citing, unknown, 1)


@pytest.mark.parametrize("case", [UBAN, EARLY])  # only `neutral` Treatments; no Treatment at all
def test_treatment_is_unknown_with_no_non_neutral_treatment_never_good_law(conn, home, case):
    assert get_treatment(conn, case, data_home=home).unknown
