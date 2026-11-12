"""Pure parsing of Citations (spec Seam 1): one Judgment's cleaned text, Opinions and paragraphs in,
Citations out. Golden expected outputs are in golden/citations/<path>.json, checked by hand."""

import json
from dataclasses import asdict
from pathlib import Path

import pytest

from indian_sc_judgments_mcp.citations.extract import parse_judgment
from indian_sc_judgments_mcp.corpus.clean import clean_text
from indian_sc_judgments_mcp.corpus.parse import opinions, paragraphs

GOLDEN = Path(__file__).parent / "golden"
EXPECTED = GOLDEN / "citations"


def parse(text: str, **own):
    paras = paragraphs(text)
    return parse_judgment(text, opinions(text, paras), paras, **own).citations


# Metadata titles of the golden Judgments.
TITLES = {
    "2014_14_185_186": "MD. JAMILUDIN NASIR  versus STATE OF WEST BENGAL",
    "2016_4_157_170": "STATE OF JHARKHAND & ORS. versus M/S CWE-SOMA CONSORTIUM",
    "2017_7_348_348": "POORAN CHANDRA JOSHI & ORS. versus BISWAN CHANDRA HARRIS (DEAD) BY L.RS.",
    "2023_4_585_595": "JOSEPH SHINE versus UNION OF INDIA",
}


def parse_golden(path: str):
    text = clean_text((GOLDEN / f"{path}.txt").read_text(encoding="utf-8"), path=path).text
    return text, parse(text, title=TITLES[path])


HAND_WRITTEN = (
    "A v. B\nThe Judgment of the Court was delivered by X, J.\n"
    "1. In Ram v. Shyam [2013] 6 SCR 453 this Court held so.\n"
    "2. Later, 2022 INSC 853 said the same, and also [1997] 1 Suppl. SCR 434.\n"
    "3. Nothing here.\n4. Nor here.\n5. Nor here.\n"
)


def test_scr_and_insc_strings_become_supreme_court_citations_with_their_place():
    cites = [c for c in parse(HAND_WRITTEN) if c.reporter]

    assert [(c.raw, c.paragraph, c.opinion, c.category) for c in cites] == [
        ("[2013] 6 SCR 453", 1, 1, "supreme_court"),
        ("2022 INSC 853", 2, 1, "supreme_court"),
        ("[1997] 1 Suppl. SCR 434", 2, 1, "supreme_court"),
    ]
    assert all(HAND_WRITTEN[c.start : c.end] == c.raw for c in cites)


def test_each_citation_carries_the_parts_resolution_matches_on():
    cites = [c for c in parse(HAND_WRITTEN) if c.reporter]

    assert [(c.reporter, c.year, c.supp, c.volume, c.page) for c in cites] == [
        ("SCR", 2013, False, 6, 453),
        ("INSC", 2022, False, None, 853),
        ("SCR", 1997, True, 1, 434),
    ]


def test_a_citation_outside_any_numbered_paragraph_has_no_paragraph_number():
    text = "Case Law Reference [2013] 6 SCR 453 relied on.\nJUDGMENT\n1. One.\n2. Two.\n3. Three.\n"

    (cite,) = parse(text)

    assert (cite.paragraph, cite.opinion) == (None, 1)


@pytest.mark.parametrize(
    ("raw", "canon"),
    [
        ("[2017)7 SCR 326", "[2017] 7 SCR 326"),  # OCR: `)` for `]`
        ("[2014] 14SCR180", "[2014] 14 SCR 180"),  # no spaces
        ("2005\n(3) SCR 666", "[2005] 3 SCR 666"),  # a line break inside the string
        ("[1959] SUPP. 1 S.C.R. 237", "[1959] Supp. 1 SCR 237"),  # Supp before the volume
        ("1963 Suppl. SCR 1", "[1963] Supp. SCR 1"),  # no volume
        ("[196112 S.C.R. 537", "[1961] 2 SCR 537"),  # OCR: `]` read as `1`, glued to the volume
        ("2022 INSC 853", "2022 INSC 853"),
    ],
)
def test_scr_and_insc_forms_parse_to_one_canonical_string(raw, canon):
    (cite,) = parse(f"See {raw} for this.")

    assert (cite.raw, cite.canon) == (raw, canon)


NAMES = (
    "JOSEPH SHINE v. UNION OF INDIA\nThe Judgment of the Court was delivered by X, J.\n"
    "1. In Joseph Shine v. Union of India [2018] 11 SCR 765 the Court ruled.\n"
    "2. See also Tata Cellular v. Union of India, which is older, and 2022 INSC 853.\n"
    "3. JOSEPH SHINE v. UNION OF INDIA [K. M. JOSEPH, J.] is a running title.\n"
    "4. It was cited in Ram Lal v. Shyam Lal\n5. [2000] 1 SCR 1 is cited alone.\n"
)


def test_case_names_are_citations_and_each_string_carries_the_name_before_it():
    # The own title in capitals (cause title, running title in paragraph 3) is not a Citation; the
    # cited case with the same parties, written in ordinary case, is.
    cites = parse(NAMES, title="JOSEPH SHINE versus UNION OF INDIA")

    assert [(c.raw, c.reporter, c.case_name, c.paragraph) for c in cites] == [
        ("Joseph Shine v. Union of India", None, "Joseph Shine v. Union of India", 1),
        ("[2018] 11 SCR 765", "SCR", "Joseph Shine v. Union of India", 1),
        ("Tata Cellular v. Union of India", None, "Tata Cellular v. Union of India", 2),
        ("2022 INSC 853", "INSC", None, 2),  # a name with text after it is not "before" the string
        ("Ram Lal v. Shyam Lal", None, "Ram Lal v. Shyam Lal", 4),
        ("[2000] 1 SCR 1", "SCR", None, 5),  # the name before a string is in the same paragraph
    ]
    assert all(NAMES[c.start : c.end] == c.raw for c in cites)


GOLDENS = ["2014_14_185_186", "2016_4_157_170", "2017_7_348_348", "2023_4_585_595"]


@pytest.mark.parametrize("path", GOLDENS)
def test_golden_judgments_give_their_hand_checked_citations(path):
    text, cites = parse_golden(path)

    expected = json.loads((EXPECTED / f"{path}.json").read_text(encoding="utf-8"))
    assert [asdict(c) for c in cites] == expected
    assert all(text[c.start : c.end] == c.raw for c in cites)
