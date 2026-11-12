"""Pure parsing of Citations (spec Seam 1): one Judgment's cleaned text, Opinions and paragraphs in,
Citations out. Golden expected outputs are in golden/citations/<path>.json, checked by hand."""

import json
from dataclasses import asdict
from pathlib import Path

import pytest

from indian_sc_judgments_mcp.citations.extract import parse_judgment
from indian_sc_judgments_mcp.citations.short_names import is_generic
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
    "2015_2_37_50": "WALTER BAU AG, LEGAL SUCCESSOR, OF THE  ORIGINAL CONTRACTOR, DYCKERHOFF & WIDMANN AG"
    " versus MUNICIPAL CORPORATION OF GREATER MUMBAI &  ANR.",
    "2019_18_990_994": "G H UNION OF INDIA & ORS. versus WING COMMANDER S.P. RATHORE",
    "2020_4_476_479": "UNION OF INDIA & ORS versus G RAMESH",
    "2023_16_859_871": "M/S BHARAT PETROLEUM CORPORATION LTD. AND ANOTHER versus ATM CONSTRUCTIONS PVT. LTD.",
    "2023_16_1209_1524": "SUPRIYO @ SUPRIYA CHAKRABORTY & ANR versus UNION OF INDIA",
    "2023_16_1209_1524_pages": "SUPRIYO @ SUPRIYA CHAKRABORTY & ANR versus UNION OF INDIA",
    "2023_4_585_595": "JOSEPH SHINE versus UNION OF INDIA",
    "2025_4_2742_2752": "NARESH KUMAR SINHA versus STATE OF BIHAR & ORS.",
}


def parse_golden(path: str):
    text = clean_text((GOLDEN / f"{path}.txt").read_text(encoding="utf-8"), path=path).text
    return text, parse(text, path=path, title=TITLES[path])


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


@pytest.mark.parametrize(
    ("raw", "canon", "category"),
    [
        ("(2014) 11 SCC 560", "[2014] 11 SCC 560", "supreme_court"),
        ("(1996) 2 SCC (Cri) 1", "[1996] 2 SCC (Cri) 1", "supreme_court"),
        ("2018 SCC OnLine SC 1921", "2018 SCC OnLine SC 1921", "supreme_court"),
        ("2012 SCC OnLine Del 1", "2012 SCC OnLine Del 1", "high_court"),
        ("AIR 1964 SC 1810", "AIR 1964 SC 1810", "supreme_court"),
        ("AIR 1931 All 429", "AIR 1931 All 429", "high_court"),
        ("2014 (14) SCALE 74", "(2014) 14 SCALE 74", "supreme_court"),
        ("JT 2001 (9) SC 266", "JT 2001 (9) SC 266", "supreme_court"),
        ("2002( 2 ) JT 329", "JT 2002 (2) SC 329", "supreme_court"),
        ("ILR (1976) 1 P&H 120", "ILR 1976 1 P&H 120", "high_court"),
        ("ILR 25 Cal 1", "ILR 25 Cal 1", "high_court"),
        ("[1914] A. C. 615", "[1914] A.C. 615", "foreign"),
        ("(1956) 1 QB 702", "[1956] 1 QB 702", "foreign"),
        ("256 U.S. 135", "256 U.S. 135", "foreign"),
        ("(1980) 125 ITR 331", "[1980] 125 ITR 331", "unknown"),
        ("[1949] F.C.R. 262", "[1949] F.C.R. 262", "unknown"),
    ],
)
def test_other_reporter_forms_parse_with_their_citation_category(raw, canon, category):
    (cite,) = parse(f"See {raw} for this.")

    assert (cite.raw, cite.canon, cite.category) == (raw, canon, category)


@pytest.mark.parametrize(
    ("raw", "canon"),
    [
        ("(2007) I SCC 477", "[2007] 1 SCC 477"),  # OCR: `I` for `1`
        ("(2013) 4 sec 35", "[2013] 4 SCC 35"),  # OCR: `sec` for `SCC`, only between a volume and a page
        ("(1999) 2 S.0.C. 10", "[1999] 2 SCC 10"),  # OCR: `0` for `C`
        ("2022:INSC: 926", "2022 INSC 926"),  # colons for spaces
        ("AIR 196l SC 1810", "AIR 1961 SC 1810"),  # OCR: `l` for `1` in the year
    ],
)
def test_ocr_damage_in_other_forms_is_repaired(raw, canon):
    (cite,) = parse(f"See {raw} for this.")

    assert (cite.raw, cite.canon) == (raw, canon)


def test_sec_alone_is_a_section_not_a_reporter():
    assert parse("Under 4 sec 35 of the Act, and (2013) sec 35.") == []


def test_an_scc_string_before_1969_is_not_a_citation():
    assert parse("See (1950) 1 SCC 12 for this.") == []


OWN = "The Judgment of the Court was delivered by X, J.\n1. Cited as [2017] 7 SCR 340 and 2017 INSC 500.\n"


def test_the_judgments_own_scr_and_insc_strings_are_not_citations():
    assert parse(OWN, path="2017_7_330_345", case_id="2017 INSC 500") == []


def test_an_scr_string_outside_the_own_page_range_is_still_a_citation():
    cites = parse(OWN, path="2017_7_341_345", case_id="2017 INSC 501")

    assert [c.raw for c in cites] == ["[2017] 7 SCR 340", "2017 INSC 500"]


@pytest.mark.parametrize(
    ("after", "paragraph", "author"),
    [
        (", para 1159, per Sikri CJ.", "para 1159", "per Sikri CJ"),
        (" at p. 188, Para 15 and so on.", "Para 15", None),
        (" (paragraph 153) which governs.", "paragraph 153", None),
        (" at paras 60 to 70 per Kapadia, C.J. held.", "paras 60 to 70", "per Kapadia, C.J."),
        (" (per Bhagwati J) held.", None, "per Bhagwati J"),
        (" at page 430 is the law.", None, None),
        (" was followed, as per Section 31.", None, None),
        (" paras 15, 17 and 18, (2001) 3 SCC 179.", "paras 15, 17 and 18", None),
        (", in para ( 12) this Court held.", "para ( 12)", None),  # 2016_4_157_170
    ],
)
def test_the_cited_paragraph_and_author_are_kept_as_written(after, paragraph, author):
    cite = parse(f"See (1973) 4 SCC 225{after}")[0]

    assert (cite.cited_paragraph, cite.cited_author) == (paragraph, author)


def test_a_citation_in_a_later_opinion_gets_that_opinions_number():
    text = (
        "JUDGMENT\nDR. D.Y. CHANDRACHUD, CJI\n"
        + "".join(f"{n}. The first opinion, paragraph {n}.\n" for n in range(1, 7))
        + "SANJAY KISHAN KAUL, J.\n"
        + "".join(f"{n}. The second opinion, paragraph {n}.\n" for n in range(1, 3))
        + "3. As held in AIR 1964 SC 1810, so it is.\n4. The end.\n5. Done.\n"
    )

    (cite,) = parse(text)

    assert (cite.opinion, cite.paragraph) == (2, 3)


NAMES = (
    "JOSEPH SHINE v. UNION OF INDIA\nThe Judgment of the Court was delivered by X, J.\n"
    "1. In Joseph Shine v. Union of India [2018] 11 SCR 765 the Court ruled.\n"
    "2. See also Tata Cellular v. Union of India, which is older, and 2022 INSC 853.\n"
    "3. JOSEPH SHINE v. UNION OF INDIA [K. M. JOSEPH, J.] is a running title.\n"
    "4. It was cited in Ram Lal v. Shyam Lal\n5. [2000] 1 SCR 1 is cited alone.\n"
    "6. Followed in State of Punjab v. Ajaib Singh [1995] 1 SCR 10.\n"
    "7. Order IV Rule JOSEPH SHINE v. UNION OF INDIA is a running title after other words.\n"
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
        ("State of Punjab v. Ajaib Singh", None, "State of Punjab v. Ajaib Singh", 6),
        ("[1995] 1 SCR 10", "SCR", "State of Punjab v. Ajaib Singh", 6),  # the whole name found before it
    ]
    assert all(NAMES[c.start : c.end] == c.raw for c in cites)


def test_the_own_title_on_the_first_line_is_not_a_citation_in_any_case():
    text = "Joseph Shine v.\nUnion of India\nJUDGMENT\n1. One.\n2. Two.\n3. Three.\n"

    assert parse(text, title="JOSEPH SHINE versus UNION OF INDIA") == []


def test_strings_joined_by_a_colon_or_equals_sign_share_one_parallel_citation_group():
    text = (
        "See [2019] 14 SCR 704 : (2020) 6 SCC 548 : 2019 INSC 1326, and 2013 (6) SCR 453 = (2014) 11 SCC 560;"
        " AIR 1964 SC 1810, (2014) 11 SCC 561."
    )

    cites = parse(text)

    assert [(c.raw, c.group) for c in cites] == [
        ("[2019] 14 SCR 704", 1),
        ("(2020) 6 SCC 548", 1),
        ("2019 INSC 1326", 1),
        ("2013 (6) SCR 453", 2),
        ("(2014) 11 SCC 560", 2),
        ("AIR 1964 SC 1810", 3),  # a `;` alone or a `,` does not join strings
        ("(2014) 11 SCC 561", 4),
    ]


def test_every_string_of_a_parallel_group_carries_the_name_before_the_first_string():
    text = "1. In Joseph Shine v. Union of India [2018] 11 SCR 765 : (2019) 3 SCC 39 = 2018 INSC 851 ruled.\n"

    cites = parse(text)

    assert [(c.raw, c.group, c.case_name) for c in cites] == [
        ("Joseph Shine v. Union of India", None, "Joseph Shine v. Union of India"),  # a name has no group
        ("[2018] 11 SCR 765", 1, "Joseph Shine v. Union of India"),
        ("(2019) 3 SCC 39", 1, "Joseph Shine v. Union of India"),
        ("2018 INSC 851", 1, "Joseph Shine v. Union of India"),
    ]


GOLDENS = [
    "2014_14_185_186",
    "2015_2_37_50",  # ocr: SCALE, `sec` for SCC
    "2016_4_157_170",
    "2017_7_348_348",
    "2019_18_990_994",  # a Supra mention of an unreported case named with a Generic party
    "2020_4_476_479",  # JT
    "2023_16_859_871",  # AIR SC and High Court, ILR, SCC OnLine, damaged INSC
    "2023_16_1209_1524",  # four Opinions
    "2023_16_1209_1524_pages",  # the same, with four whole pages: strings in each Opinion
    "2023_4_585_595",
    "2025_4_2742_2752",  # foreign reporters
]


@pytest.mark.parametrize("path", GOLDENS)
def test_golden_judgments_give_their_hand_checked_citations(path):
    text, cites = parse_golden(path)

    expected = json.loads((EXPECTED / f"{path}.json").read_text(encoding="utf-8"))
    assert [asdict(c) for c in cites] == expected
    assert all(text[c.start : c.end] == c.raw for c in cites)


SUPRA = (
    "A v. B\nThe Judgment of the Court was delivered by X, J.\n"
    "1. In Antrix Corporation Limited v. Devas Multimedia [2013] 6 SCR 453 the point was settled.\n"
    "2. In Antrix (supra), this Court held so.\n"
)


def links(cites):
    """Each Supra mention or Short name with the raw text of the Citation it refers to."""
    return [
        (c.raw, cites[c.refers_to].raw if c.refers_to is not None else None, c.matches)
        for c in cites
        if c.matches is not None
    ]


def test_a_supra_mention_links_to_the_first_string_of_the_earlier_case():
    cites = parse(SUPRA)

    assert links(cites) == [("Antrix (supra)", "[2013] 6 SCR 453", 1)]
    (mention,) = [c for c in cites if c.matches is not None]
    assert (mention.reporter, mention.case_name, mention.category, mention.paragraph) == (
        None,
        None,
        "unknown",
        2,
    )


def test_a_bare_short_name_links_to_the_earlier_case_but_a_hyphenated_party_does_not():
    text = (
        "1. Joseph Shine v. Union of India [2018] 11 SCR 765 is the case.\n"
        "2. In Joseph Shine case, the scheme was read down; counsel for the petitioner-Joseph Shine agreed.\n"
    )

    assert links(parse(text)) == [("Joseph Shine", "[2018] 11 SCR 765", 1)]


def test_a_bare_short_name_that_is_the_leading_part_of_a_party_links_to_the_earlier_case():
    text = (
        "1. Kesavananda Bharati v. State of Kerala (1973) 4 SCC 225 set out the basic structure.\n"
        "2. Kesavananda held so, and the Bench in Kesavananda Bharati agreed.\n"
    )

    assert links(parse(text)) == [
        ("Kesavananda", "(1973) 4 SCC 225", 1),
        ("Kesavananda Bharati", "(1973) 4 SCC 225", 1),
    ]


def test_common_words_and_short_words_are_not_short_names():
    text = (
        "1. Section Officer Karnataka v. Mohan Das (2001) 3 SCC 1 and Ram Lal v. Shyam (2002) 1 SCC 2.\n"
        "2. Inspector Raghav Rao v. Hari (2003) 2 SCC 3 differs.\n"
        "3. Section 9 applies. Ram did not agree. The Inspector and the officer are named.\n"
    )

    assert links(parse(text)) == []


def test_a_capitalised_word_also_written_in_lower_case_is_not_a_short_name():
    text = (
        "1. Indian Oil Corporation v. Amritsar Gas (1991) 1 SCC 533 decided it.\n"
        "2. Indian law applies to every indian company, and Amritsar Gas is bound.\n"
    )

    assert links(parse(text)) == [("Amritsar Gas", "(1991) 1 SCC 533", 1)]


def test_leading_words_followed_by_the_rest_of_their_party_are_not_a_short_name():
    # 2023_4_585_595: `Towers 16 & 17 in Emerald Court` names a building, not the case.
    text = (
        "1. Supertech Limited v. Emerald Court Owner Resident Welfare Association (2021) 10 SCC 1.\n"
        "2. The towers in Emerald Court, Sector 93A, were built.\n"
    )

    assert links(parse(text)) == []


def test_a_name_before_its_earlier_case_is_not_a_short_name():
    text = "1. Joseph Shine spoke first.\n2. Joseph Shine v. Union of India [2018] 11 SCR 765 came later.\n"

    assert links(parse(text)) == []


def test_a_supra_mention_that_matches_no_earlier_case_links_to_nothing():
    text = "1. In Pricol Limited (supra), it was held.\n2. Antrix v. Devas [2013] 6 SCR 453 came later.\n"

    assert links(parse(text)) == [("Pricol Limited (supra)", None, 0)]


def test_a_mention_that_matches_two_earlier_cases_is_ambiguous():
    text = (
        "1. Ram Singh v. Mohan Lal [2000] 1 SCR 1 and Ram Singh v. Gopal Das [2001] 1 SCR 2 differ.\n"
        "2. In Ram Singh (supra), and in Ram Singh, the Court held.\n"
    )

    assert links(parse(text)) == [("Ram Singh (supra)", None, 2), ("Ram Singh", None, 2)]


def test_a_supra_mention_links_to_a_case_cited_in_an_earlier_opinion():
    text = (
        "JUDGMENT\nDR. D.Y. CHANDRACHUD, CJI\n"
        "1. In Navtej Singh Johar v. Union of India [2018] 7 SCR 379 the law changed.\n"
        + "".join(f"{n}. The first opinion, paragraph {n}.\n" for n in range(2, 7))
        + "SANJAY KISHAN KAUL, J.\n"
        + "".join(f"{n}. The second opinion, paragraph {n}.\n" for n in range(1, 5))
        + "5. I agree with what Navtej Singh Johar (supra) held.\n"
    )

    cites = parse(text)

    assert links(cites) == [("Navtej Singh Johar (supra)", "[2018] 7 SCR 379", 1)]
    assert [c.opinion for c in cites if c.matches is not None] == [2]


@pytest.mark.parametrize(
    ("party", "generic"),
    [
        ("State of Punjab", True),
        ("State of U.P.", True),
        ("The State of Bihar & Ors.", True),
        ("Union of India", True),
        ("U.O.I.", True),
        ("Union of India through Secretary", True),
        ("Commissioner of Income Tax", True),
        ("C.I.T.", True),
        ("Commissioner of Central Excise", True),
        ("Collector of Customs", True),
        ("Government of NCT of Delhi", True),
        ("Central Bureau of Investigation", True),
        ("King-Emperor", True),
        ("Ram Avtar", False),
        ("Tata Cellular", False),
        ("Delhi Administration", False),
        ("Statesman Ltd.", False),
    ],
)
def test_the_generic_party_list(party, generic):
    assert is_generic(party) is generic


def test_a_generic_party_is_never_a_short_name():
    text = (
        "1. Tata Cellular v. Union of India [1994] 2 Suppl. SCR 122 is the case.\n"
        "2. Union of India relies on Tata Cellular, and Union of India (supra) is no name for it.\n"
    )

    assert links(parse(text)) == [
        ("Tata Cellular", "[1994] 2 Suppl. SCR 122", 1),
        ("Union of India (supra)", None, 0),
    ]


def test_the_parties_of_a_case_name_written_again_are_not_short_names():
    # 2025_4_2742_2752: `v` with no dot is not read as a case name, but its parties are no Short names.
    text = (
        "1. Derry v. Peek (1889) 14 AC 337 and Sadhu Singh etc. v. Pritam Singh, Etc. ILR (1976) 1 P&H 120.\n"
        "2. In the case of Derry v Peek: (1889) 14 AC 337, and in Sadhu Singh etc. v. Pritam Singh.\n"
    )

    assert links(parse(text)) == []


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        # Supra names are shorter than the case name written first.
        ("2015_2_37_50", ("Antrix (supra)", "2013 (6) SCR 453", 1)),
        # A bare Short name: `In Joseph Shine case`.
        ("2023_4_585_595", ("Joseph Shine", "[2018] 11 SCR 765", 1)),
        ("2023_4_585_595", ("Gurdip Singh Uban (supra)", "(2000) 7 SCC 296", 1)),
        # The earlier Citation is a name only, so the mention will stay Unresolved but keeps its link.
        ("2019_18_990_994", ("Ram Avtar (supra)", "Union of India and Ors. Versus Ram Avtar", 1)),
        # A Supra mention in Opinion 3 links to a name in an earlier paragraph of the same Opinion.
        ("2023_16_1209_1524", ("K.S. Puttaswamy (supra)", "K.S. Puttaswamy v. Union of I.", 1)),
    ],
)
def test_golden_supra_mentions_and_short_names_link_to_the_earlier_case(path, expected):
    _, cites = parse_golden(path)

    assert expected in links(cites)
