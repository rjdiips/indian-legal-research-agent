"""Headnote labels (spec Seam 1, ticket 11): the editorial labels that `parse_judgment` finds, each with
the cases of the list it applies to."""

import json
from pathlib import Path

from indian_sc_judgments_mcp.citations.extract import parse_judgment
from indian_sc_judgments_mcp.corpus.clean import clean_text
from indian_sc_judgments_mcp.corpus.parse import opinions, paragraphs

DELIVERY = "The Judgment of the Court was delivered by X, J.\n1. The appeal is dismissed.\n"


def labels(headnote: str, body: str = DELIVERY):
    """Each headnote label as (label, label text, the raw texts of each case's Citations)."""
    text = "A v. B\n" + headnote + "\n" + body
    paras = paragraphs(text)
    parsed = parse_judgment(text, opinions(text, paras), paras)
    return [
        (h.label, text[h.start : h.end], [[parsed.citations[i].raw for i in case] for case in h.cases])
        for h in parsed.headnotes
    ]


def test_an_overruled_suffix_labels_the_one_case_before_it():
    assert labels("Ram Singh v. Mohan Lal (2005) 2 SCC 479 – overruled.") == [
        ("overruled", "– overruled", [["Ram Singh v. Mohan Lal", "(2005) 2 SCC 479"]])
    ]


def test_one_suffix_labels_every_case_of_the_list_before_it():
    headnote = (
        "[Paras 11, 18] [1089-H; 1090-A-C] Ram Singh v. Mohan Lal (2002) 5 SCC 548; Sita Devi v. State of"
        " Bihar (1995) 5 SCC 119 : [1995] 2 SCR 10; In re Special Reference 1 of 1964 [1965] 1 SCR 413"
        " – overruled."
    )
    assert labels(headnote) == [
        ("overruled", "– overruled", [
            ["Ram Singh v. Mohan Lal", "(2002) 5 SCC 548"],
            ["Sita Devi v. State of Bihar", "(1995) 5 SCC 119", "[1995] 2 SCR 10"],
            ["[1965] 1 SCR 413"],  # its name is not read as a Citation, but the case is in the list
        ])
    ]  # fmt: skip


def test_a_second_list_starts_after_the_previous_suffix():
    headnote = (
        "Ram Singh v. Mohan Lal (2002) 5 SCC 548 – relied on Sita Devi v. State of Bihar (1995) 5 SCC 119;"
        " Gopal Das v. Hari Ram (2001) 4 SCC 262 – referred to."
    )
    assert labels(headnote) == [
        ("followed", "– relied on", [["Ram Singh v. Mohan Lal", "(2002) 5 SCC 548"]]),
        ("neutral", "– referred to", [
            ["Sita Devi v. State of Bihar", "(1995) 5 SCC 119"],
            ["Gopal Das v. Hari Ram", "(2001) 4 SCC 262"],
        ]),
    ]  # fmt: skip


def test_each_case_law_reference_row_labels_its_own_case():
    headnote = (
        "Case Law Reference (2005) 2 SCC 479 overruled Para 1 [1993] 3 Suppl. SCR 615 relied on Para 4"
        " [1954] SCR 1005 followed Para4 [2006] 3 Suppl. SCR 558 referred to.\nPara 10"
    )
    assert labels(headnote) == [
        ("overruled", "overruled", [["(2005) 2 SCC 479"]]),
        ("followed", "relied on", [["[1993] 3 Suppl. SCR 615"]]),
        ("followed", "followed", [["[1954] SCR 1005"]]),
        ("neutral", "referred to", [["[2006] 3 Suppl. SCR 558"]]),
    ]


def test_a_table_row_label_after_several_cases_is_a_scrambled_table_and_gives_no_label():
    # `2015_10_1049_1066`: the columns come out of order, so no label can be matched to its case.
    headnote = (
        "Case Law Reference 1989 (2) SCR 697 2005 (1) SCR 913 2002 (3) Suppl. SCR 587 Referred to"
        " Para 8, 17, 19 Relied on.\nPara 21 Referred to. Para 24"
    )
    assert labels(headnote) == []


def test_an_appeal_outcome_gives_no_label_but_is_kept_to_be_counted():
    headnote = "Info Park Kerala v. Assistant Commissioner (2008) 4 KLT 782 - affirmed."
    assert labels(headnote) == [
        (None, "- affirmed", [["Info Park Kerala v. Assistant Commissioner", "(2008) 4 KLT 782"]])
    ]


def test_a_hyphen_and_an_en_dash_are_both_label_dashes_but_a_hyphenated_word_is_not():
    headnote = (
        "Ram Singh v. Mohan Lal (2002) 5 SCC 548 - distinguished. Sita Devi v. State of Bihar"
        " (1995) 5 SCC 119 – doubted. The above-cited cases were heard."
    )
    assert [(h[0], h[1]) for h in labels(headnote)] == [
        ("distinguished", "- distinguished"),
        ("doubted", "– doubted"),
    ]


def test_a_label_with_no_case_right_before_it_is_left_out():
    headnote = "Sutherland, Statutes and Statutory Construction (Callaghan, 1943) – referred to."
    assert labels(headnote) == []


GOLDEN = Path(__file__).parent / "golden"


def test_a_golden_headnote_gives_its_hand_checked_labels_and_no_pattern_label():
    # "HUDA v. Sunita (2005) 2 SCC 479 – overruled." and its `Case Law Reference` table. The pattern
    # Treatment of the HUDA Citation stays `neutral` (the end-to-end test checks the stored rows).
    path = "2019_12_516_531"
    text = clean_text((GOLDEN / f"{path}.txt").read_text(encoding="utf-8"), path=path).text
    paras = paragraphs(text)
    parsed = parse_judgment(text, opinions(text, paras), paras, path=path)
    got = [
        dict(label=h.label, start=h.start, end=h.end, text=text[h.start : h.end],
             cases=[[parsed.citations[i].raw for i in case] for case in h.cases])
        for h in parsed.headnotes
    ]  # fmt: skip
    assert got == json.loads((GOLDEN / "headnotes" / f"{path}.json").read_text(encoding="utf-8"))
    huda = {i for h in parsed.headnotes for case in h.cases for i in case if h.label == "overruled"}
    assert not any(huda & set(t.citations) for t in parsed.treatments)
