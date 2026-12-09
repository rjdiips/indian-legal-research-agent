"""The masker is a pure function: paragraph text, Citation spans and Gold names in; query or drop out."""

import datetime as dt
import re

from hypothesis import given
from hypothesis import strategies as st

from legal_agent.eval.mask import MaskReport, _gold
from legal_agent.eval.masking import (
    MAX_DISTINCTIVE_DOCUMENTS,
    Dropped,
    Gold,
    Masked,
    distinctive_words,
    mask,
)

FILLER = (
    "The learned counsel submitted that the principle is settled and that the High Court was wrong "
    "to depart from it when it refused relief on the facts of this particular matter before us today."
)


def spans_of(text: str, *needles: str) -> list[tuple[int, int]]:
    out = []
    for n in needles:
        i = text.index(n)
        out.append((i, i + len(n)))
    return out


def test_a_string_citation_becomes_a_marker():
    text = f"{FILLER} See [2013] 6 SCR 453 for the rule."
    got = mask(text, spans_of(text, "[2013] 6 SCR 453"), Gold())
    assert got == Masked(f"{FILLER} See [CITATION] for the rule.")


def test_a_parallel_citation_is_one_marker():
    text = f"{FILLER} (1996) 4 SCC 208 : 1996 (3) SCR 532 held so."
    got = mask(text, spans_of(text, "(1996) 4 SCC 208", "1996 (3) SCR 532"), Gold())
    assert got == Masked(f"{FILLER} [CITATION] held so.")


def test_a_list_of_three_cases_is_one_marker():
    text = f"{FILLER} Cases: AIR 1964 SC 1810; (2014) 11 SCC 560, and 2022 INSC 853 apply."
    got = mask(text, spans_of(text, "AIR 1964 SC 1810", "(2014) 11 SCC 560", "2022 INSC 853"), Gold())
    assert got == Masked(f"{FILLER} Cases: [CITATION] apply.")


def test_words_between_markers_keep_them_apart():
    text = f"{FILLER} AIR 1964 SC 1810 was followed in (2014) 11 SCC 560 recently."
    got = mask(text, spans_of(text, "AIR 1964 SC 1810", "(2014) 11 SCC 560"), Gold())
    assert got == Masked(f"{FILLER} [CITATION] was followed in [CITATION] recently.")


def test_case_name_supra_and_short_name_spans_are_masked_too():
    text = f"{FILLER} In Antrix v. Devas (supra) and Antrix the Court held the rule."
    got = mask(text, spans_of(text, "Antrix v. Devas (supra)", "Antrix the"), Gold())
    assert isinstance(got, Masked) and "Antrix" not in got.query.replace("[CITATION]", "")


def test_pinpoint_text_after_a_string_is_kept():
    text = f"{FILLER} See (2014) 11 SCC 560, para 1159, per Sikri CJ, for the rule."
    got = mask(text, spans_of(text, "(2014) 11 SCC 560"), Gold())
    assert got == Masked(f"{FILLER} See [CITATION], para 1159, per Sikri CJ, for the rule.")


def test_a_gold_party_name_left_in_the_text_is_a_leak():
    text = f"{FILLER} Gurbaksh Singh Sibbia is the leading authority here."
    got = mask(text, [], Gold(names=("Gurbaksh Singh Sibbia", "State of Punjab")))
    assert got == Dropped("leak_name")


def test_a_generic_party_is_not_a_leak():
    text = f"{FILLER} The State of Punjab appealed against the order below."
    assert isinstance(mask(text, [], Gold(names=("State of Punjab",))), Masked)


def test_a_distinctive_word_of_a_gold_name_left_in_the_text_is_a_leak():
    text = f"{FILLER} Burmah was the authority relied on for the rule."
    got = mask(text, [], Gold(names=("Burmah Shell",), distinctive=("burmah",)))
    assert got == Dropped("leak_name", "word")


def test_only_a_whole_distinctive_word_is_a_leak():
    text = f"{FILLER} Burbank and the surrounding area are not the case."
    assert isinstance(mask(text, [], Gold(distinctive=("burmah",))), Masked)


def test_distinctive_words_are_matched_in_any_case():
    text = f"{FILLER} SHANKAR was the authority relied on for the rule."
    assert mask(text, [], Gold(distinctive=("shankar",))) == Dropped("leak_name", "word")


def test_distinctive_words_need_four_letters_and_skip_a_generic_party():
    names = ("Burmah Shell", "State of Punjab", "Ram")
    frequencies = {"burmah": 3, "shell": 2_000, "state": 10_000, "punjab": 500}

    words = distinctive_words(names, frequencies)

    assert words == ("burmah",)  # `shell` is too common, the generic name and `ram` are skipped


def test_a_word_over_the_frequency_limit_is_not_distinctive():
    over = MAX_DISTINCTIVE_DOCUMENTS + 1
    assert distinctive_words(("Burmah Shell",), {"burmah": over, "shell": over}) == ()


def test_a_gold_citation_string_left_in_the_text_is_a_leak():
    text = f"{FILLER} The rule in [2013] 6 S.C.R. 453 applies."
    got = mask(text, [], Gold(citations=("[2013] 6 S.C.R. 453",)))
    assert got == Dropped("leak_citation")


def test_fewer_than_25_words_is_too_short():
    text = "See [2013] 6 SCR 453 and the rule stated there about bail applies."
    assert mask(text, spans_of(text, "[2013] 6 SCR 453"), Gold()) == Dropped("too_short")


def test_markers_do_not_count_as_words():
    text = "(2014) 11 SCC 560; AIR 1964 SC 1810 x; " + "AIR 1950 SC 1 x; " * 12
    found = re.finditer(r"\(2014\) 11 SCC 560|AIR \d+ SC \d+", text)
    spans = [(m.start(), m.end()) for m in found]
    assert mask(text, spans, Gold()) == Dropped("too_short")


@given(
    st.text(alphabet="abcdefg hijk. ", min_size=0, max_size=200),
    st.sampled_from(["Ramesh Chandra", "Anil Kumar Mehta"]),
    st.sampled_from(["[2013] 6 S.C.R. 453", "2022 INSC 853"]),
    st.booleans(),
    st.booleans(),
    st.booleans(),
)
def test_no_kept_query_holds_a_gold_name_or_citation(noise, name, cite, mask_name, mask_cite, mask_word):
    distinctive = (norm_party_name_word := name.split()[0].lower(),)
    text = f"{FILLER} {noise} {name} {cite} {FILLER}"
    start_name = len(FILLER) + 1 + len(noise) + 1
    start_cite = start_name + len(name) + 1
    spans = []
    if mask_name:
        spans.append((start_name, start_name + len(name)))
    if mask_cite:
        spans.append((start_cite, start_cite + len(cite)))
    word_start = start_name
    if mask_word:
        spans.append((word_start, word_start + len(norm_party_name_word)))
    got = mask(text, spans, Gold(names=(name,), citations=(cite,), distinctive=distinctive))
    if isinstance(got, Masked):
        low = got.query.lower()
        assert name.lower() not in low
        assert cite.lower() not in low
        assert norm_party_name_word not in low


def test_and_joins_markers_in_any_case():
    text = f"{FILLER} AIR 1964 SC 1810 And (2014) 11 SCC 560 settle it."
    got = mask(text, spans_of(text, "AIR 1964 SC 1810", "(2014) 11 SCC 560"), Gold())
    assert got == Masked(f"{FILLER} [CITATION] settle it.")


def test_an_undated_gold_judgment_leaves_out_the_whole_case():
    report = MaskReport("snapshot")
    gold = _gold(
        [
            ("dated", dt.date(1990, 1, 1), True, "A", "B", None),
            ("undated", None, True, "C", "D", None),
        ],
        dt.date(2000, 1, 1),
        report,
    )

    assert gold == {}
    assert report.no_date_cases == 1
