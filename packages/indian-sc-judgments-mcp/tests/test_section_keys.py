"""Section keys are a pure function: text and the Act list in, keys out (ticket 08)."""

from indian_sc_judgments_mcp.search.section_keys import ACTS, section_keys


def test_the_four_ways_of_writing_section_438_crpc_give_one_key():
    texts = [
        "Section 438 CrPC gives anticipatory bail.",
        "s. 438 of the Code of Criminal Procedure, 1973 gives anticipatory bail.",
        "Sec. 438 Cr.P.C. gives anticipatory bail.",
        "The Code of Criminal Procedure, 1973 applies. Under section 438 of the Code, bail is possible.",
    ]

    assert [section_keys(t) for t in texts] == [["crpc-1973:438"]] * 4


def test_a_mention_with_no_act_named_before_it_gives_no_key():
    assert section_keys("Section 438 gives anticipatory bail.") == []


def test_an_article_is_the_constitution():
    assert section_keys("Article 21 protects the right to life.") == ["constitution:21"]


def test_the_last_act_named_before_the_mention_is_the_one_used():
    text = (
        "The Indian Penal Code, 1860 was read with the Code of Criminal Procedure, 1973."
        " Section 438 applies."
    )
    assert section_keys(text) == ["crpc-1973:438"]


def test_a_section_letter_is_kept():
    assert section_keys("Section 438A CrPC applies.") == ["crpc-1973:438A"]


def test_repeated_mentions_give_each_key_once():
    assert section_keys("Section 438 CrPC and section 438 CrPC again.") == ["crpc-1973:438"]


def test_the_committed_act_list_names_its_dataset():
    assert ACTS.dataset_record_id == "5088102"
    assert {"crpc-1973", "ipc-1860", "cpc-1908", "bns-2023", "bnss-2023"} <= {a.key for a in ACTS.acts}
