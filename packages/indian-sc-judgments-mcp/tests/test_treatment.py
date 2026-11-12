"""Pattern Treatments (spec Seam 1): the Treatment sentences that `parse_judgment` finds, each with its
pattern label or a `multi_case` mark and the Citations inside it."""

import json
from pathlib import Path

import pytest

from indian_sc_judgments_mcp.citations.extract import parse_judgment
from indian_sc_judgments_mcp.corpus.clean import clean_text
from indian_sc_judgments_mcp.corpus.parse import opinions, paragraphs

HEAD = "A v. B\nThe Judgment of the Court was delivered by X, J.\n"
CASE = "1. In Ram Singh v. Mohan Lal [2013] 6 SCR 453 the point was settled.\n"


def treatments(body: str):
    """Each Treatment sentence as (label, sentence text, raw texts of the Citations in it)."""
    text = HEAD + CASE + body
    paras = paragraphs(text)
    parsed = parse_judgment(text, opinions(text, paras), paras)
    return [
        (t.label, text[t.start : t.end], [parsed.citations[i].raw for i in t.citations])
        for t in parsed.treatments
    ]


def test_a_sentence_where_the_court_overrules_a_case_labels_it_overruled():
    assert treatments("2. Accordingly, we overrule the view taken in Ram Singh (supra). It is so.\n") == [
        ("overruled", "Accordingly, we overrule the view taken in Ram Singh (supra).", ["Ram Singh (supra)"])
    ]


def test_negated_signals_give_no_treatment():
    body = (
        "2. Ram Singh (supra) has not been overruled.\n"
        "3. Ram Singh (supra) need not be doubted.\n"
        "4. Ram Singh (supra) was not followed.\n"  # `not followed` must never become `followed`
        "5. Ram Singh (supra) has never been distinguished.\n"
    )
    assert treatments(body) == []


def test_a_sentence_with_a_negated_and_a_plain_signal_keeps_the_plain_one():
    assert [
        t[0] for t in treatments("2. Ram Singh (supra) was not doubted; we follow Ram Singh (supra).\n")
    ] == ["followed"]


def test_a_sentence_that_reports_what_another_court_did_gives_no_treatment():
    # ADR-0004: a Treatment is the Citing Judgment's own act.
    body = (
        "2. Ram Singh (supra) was overruled in a later case.\n"
        "3. Ram Singh (supra) has been referred to a larger Bench.\n"
        "4. Ram Singh (supra), which is relied on by the learned counsel, is clear.\n"
        "5. The High Court followed Ram Singh (supra).\n"
    )
    assert treatments(body) == []


def test_first_person_and_present_tense_signals_are_the_courts_own_act():
    body = (
        "2. We have followed Ram Singh (supra).\n"
        "3. Ram Singh (supra) is hereby overruled.\n"
        "4. We deem it appropriate to refer the issue in Ram Singh (supra) to a larger Bench.\n"
        "5. Ram Singh (supra) is distinguishable on facts.\n"
    )
    assert [t[0] for t in treatments(body)] == ["followed", "overruled", "doubted", "distinguished"]


def test_overruled_objections_and_pleas_give_no_treatment():
    body = (
        "2. In view of Ram Singh (supra), we overruled the objections raised by the respondent.\n"
        "3. The plea based on Ram Singh (supra) is overruled.\n"
        "4. Counsel urged us to overrule Ram Singh (supra).\n"
    )
    assert treatments(body) == []


def test_a_signal_inside_a_quotation_is_another_judgments_act():
    body = "2. The Constitution Bench said: “The decision in Ram Singh (supra) is hereby overruled.”\n"
    assert treatments(body) == []


def test_a_sentence_that_names_two_distinct_cases_is_a_multi_case_candidate():
    body = (
        "2. In Gopal Das v. State of Punjab [2014] 1 SCR 783 a different view was taken.\n"
        "3. We overrule both Ram Singh (supra) and Gopal Das (supra).\n"
    )
    assert treatments(body) == [
        ("multi_case", "We overrule both Ram Singh (supra) and Gopal Das (supra).",
         ["Ram Singh (supra)", "Gopal Das (supra)"]),
    ]  # fmt: skip


def test_one_case_named_twice_in_a_sentence_is_one_case():
    # Distinct cases are counted after Supra and Short name linking.
    body = "2. We follow Ram Singh v. Mohan Lal (2013) 4 SCC 1, and Ram Singh (supra) governs.\n"
    assert [(t[0], t[2]) for t in treatments(body)] == [
        ("followed", ["Ram Singh v. Mohan Lal", "(2013) 4 SCC 1", "Ram Singh (supra)"])
    ]


def test_headnotes_table_rows_and_editorial_labels_give_no_treatment():
    text = (
        "A v. B\nHeadnote: Ram Singh v. Mohan Lal [2013] 6 SCR 453 – overruled.\n"
        "Case Law Reference [2013] 6 SCR 453 overruled Para 2\n"
        "The Judgment of the Court was delivered by X, J.\n"
        "1. We consider Ram Singh v. Mohan Lal [2013] 6 SCR 453 – followed. Nothing more.\n"
        "2. See [2013] 6 SCR 453 relied on para 4.\n"
    )
    paras = paragraphs(text)
    assert parse_judgment(text, opinions(text, paras), paras).treatments == []


def test_an_exact_repeat_of_a_treatment_sentence_is_dropped():
    body = "2. We follow Ram Singh (supra).\n3. We follow Ram Singh (supra).\n"
    assert [t[1] for t in treatments(body)] == ["We follow Ram Singh (supra)."]


GOLDEN = Path(__file__).parent / "golden"


def golden_treatments(path: str) -> list[dict]:
    text = clean_text((GOLDEN / f"{path}.txt").read_text(encoding="utf-8"), path=path).text
    paras = paragraphs(text)
    parsed = parse_judgment(text, opinions(text, paras), paras, path=path)
    return [
        dict(label=t.label, start=t.start, end=t.end, sentence=text[t.start : t.end],
             citations=[parsed.citations[i].raw for i in t.citations])
        for t in parsed.treatments
    ]  # fmt: skip


@pytest.mark.parametrize(
    "path",
    [
        "2018_6_683_687",  # a true `overruled`: "we overrule ... in MSP Infrastructures Ltd. (supra)"
        "2015_12_190_201",  # negated: "was discussed in Maya Rani Punj but was not overruled"
        "2022_2_120_125",  # an overruled objection: "we overruled the objections raised by ..."
        "2021_7_528_531",  # third case: "... (supra) ... has been expressly overruled by this Court in"
        "2018_12_885_894",  # `multi_case`: "Laddu Ram (supra) and ... Murugan (supra) ... are overruled"
        "2018_14_1230_1235",  # `followed`: "We follow the view expressed by this Court in ..."
        "2019_3_529_534",  # `distinguished`: "in our view, is distinguishable on facts"
        "2020_1_120_124",  # `doubted`: "we deem it appropriate to refer the issue ... to a larger Bench"
        "2023_4_585_595",  # third case: "the Court has followed the judgment by this Court in ..."
        "2023_16_859_871",
    ],
)
def test_golden_judgments_give_their_hand_checked_treatment_sentences(path):
    expected = json.loads((GOLDEN / "treatments" / f"{path}.json").read_text(encoding="utf-8"))
    assert golden_treatments(path) == expected
