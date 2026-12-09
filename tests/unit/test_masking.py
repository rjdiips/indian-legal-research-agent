"""The masker is a pure function: paragraph text, Citation spans and Gold names in; query or drop out."""

import datetime as dt
import re

from hypothesis import given
from hypothesis import strategies as st

from legal_agent.eval.mask import MaskReport, _gold
from legal_agent.eval.masking import (
    MAX_DISTINCTIVE_DOCUMENTS,
    MAX_NEAR_MARKER_DOCUMENTS,
    NEAR_MARKER_WORDS,
    Dropped,
    Gold,
    Masked,
    distinctive_words,
    judgment_start,
    leaks_gold_word,
    mask,
    near_marker_words,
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


# Fix 1: a Gold party word next to a marker names the case even when it is too common to be
# `distinctive` on its own (verification 1b).


def test_a_gold_party_word_next_to_a_marker_is_a_leak():
    text = f"{FILLER} Burmah [CITATION] cases were considered."
    got = mask(text, [], Gold(names=("Burmah Shell",), near_marker=("burmah",)))
    assert got == Dropped("leak_name", "near_marker")


def test_a_gold_party_word_within_six_words_of_a_marker_is_a_leak():
    text = f"{FILLER} Burmah " + "filler " * NEAR_MARKER_WORDS + "[CITATION] cases were considered."
    got = mask(text, [], Gold(names=("Burmah Shell",), near_marker=("burmah",)))
    assert got == Dropped("leak_name", "near_marker")


def test_a_gold_party_word_further_than_six_words_from_a_marker_is_kept():
    text = f"{FILLER} Burmah " + "filler " * (NEAR_MARKER_WORDS + 1) + "[CITATION] cases were considered."
    assert isinstance(mask(text, [], Gold(names=("Burmah Shell",), near_marker=("burmah",))), Masked)


def test_a_gold_party_word_far_from_a_marker_is_not_a_leak():
    # "narcotics" is common enough to be a near-marker word (713 chunks), but the marker is 7 words away.
    near = near_marker_words(("Narcotics Control",), {"narcotics": 713, "control": 5000})
    filler = "filler " * (NEAR_MARKER_WORDS + 1)
    text = f"{FILLER} illicit traffic in narcotics drugs {filler}[CITATION]."
    assert near == ("narcotics",)
    assert isinstance(mask(text, [], Gold(near_marker=near)), Masked)


def test_near_marker_words_include_a_word_above_the_distinctive_limit():
    assert near_marker_words(("Burmah Shell",), {"burmah": 315, "shell": 5000}) == ("burmah",)


def test_near_marker_words_stop_above_their_own_limit():
    over = MAX_NEAR_MARKER_DOCUMENTS + 1
    assert near_marker_words(("Burmah Shell",), {"burmah": over, "shell": over}) == ()


def test_near_marker_words_skip_a_generic_party_and_short_words():
    assert near_marker_words(("State of Punjab",), {"state": 5, "punjab": 5}) == ()
    assert near_marker_words(("Ram Das",), {"ram": 5, "das": 5}) == ()


def test_a_common_party_word_next_to_a_marker_is_not_a_leak_above_the_limit():
    over = MAX_NEAR_MARKER_DOCUMENTS + 1
    text = f"{FILLER} Burmah [CITATION] cases were considered."
    near = near_marker_words(("Burmah Shell",), {"burmah": over})
    got = mask(text, [], Gold(names=("Burmah Shell",), near_marker=near))
    assert isinstance(got, Masked)


@given(st.integers(min_value=0, max_value=10), st.booleans())
def test_the_prd_section_11_property_covers_a_gold_party_word_near_a_marker(gap, mask_word):
    word = "burmah"
    text = f"{FILLER} {word} " + "filler " * gap + f"[CITATION] {FILLER}"
    spans = spans_of(text, word) if mask_word else []
    got = mask(text, spans, Gold(names=("Burmah Shell",), near_marker=(word,)))
    if isinstance(got, Masked):
        assert gap > NEAR_MARKER_WORDS or word not in got.query


# Fix 2: window cases start after the line where the judgment proper starts.

START_LINE_PATTERNS = (
    "The Judgment of the Court was delivered by RAMASWAMY, J.\n",
    "The judgment of A. K. Sarkar and M. Hidayatullah JJ. was delivered by Sarkar J.\n",
    "The Court delivered the following Judgment:\n",
    "The following Order of the Court was delivered :\n",
    "JUDGMENT\n",
    "RAMASWAMY, J.-This appeal is directed against the order below.\n",
)


def test_judgment_start_finds_each_start_line_pattern():
    for line in START_LINE_PATTERNS:
        text = f"A headnote paragraph.\n{line}The body follows here.\n"
        offset = judgment_start(text)
        assert offset is not None, line
        assert text[offset:].startswith(line)


def test_judgment_start_returns_none_when_there_is_no_start_line():
    assert judgment_start("A headnote.\nOnly body text, with no delivery line.\n") is None


def test_judgment_start_ignores_a_start_line_quoted_in_the_headnote():
    quoted = 'The editor wrote "The Judgment of the Court was delivered by X, J." in the headnote.\n'
    real = "The Judgment of the Court was delivered by Y, J.\n"
    text = f"{quoted}{real}The body follows here.\n"

    offset = judgment_start(text)

    assert offset is not None
    assert text[offset:].startswith(real)


def test_judgment_start_ignores_a_start_line_quoted_with_smart_quotes():
    quoted = "The editor wrote “The Judgment of the Court was delivered by X, J.” in the headnote.\n"
    real = "The Judgment of the Court was delivered by Y, J.\n"
    text = f"{quoted}{real}The body follows here.\n"

    offset = judgment_start(text)

    assert offset is not None
    assert text[offset:].startswith(real)


def test_a_closed_smart_quote_before_a_real_start_line_does_not_hide_it():
    text = "He said “no”. The Judgment of the Court was delivered by Z, J.\nThe body follows here.\n"

    offset = judgment_start(text)

    assert offset == 0


def test_judgment_start_ignores_a_delivery_phrase_inside_headnote_prose():
    prose = "The headnote says the judgment of the Court was delivered by X, J.; the real line follows.\n"
    real = "The Judgment of the Court was delivered by Y, J.\n"
    text = f"{prose}{real}The body follows here.\n"

    offset = judgment_start(text)

    assert offset is not None
    assert text[offset:].startswith(real)


def test_judgment_start_ignores_a_headnote_phrase_that_mentions_delivery():
    text = (
        "Where a case was heard by two Judges and the judgment was signed by both but it was "
        "delivered in court by one after the death of the other, there was no valid judgment.\n"
        "The Judgment of the Court was delivered by Y, J.\nThe body follows here.\n"
    )

    offset = judgment_start(text)

    assert offset is not None
    assert text[offset:].startswith("The Judgment of the Court was delivered by Y")


# The *may leak* flag: the query still holds a Gold party word after masking (ticket 16).


def test_a_gold_party_word_in_the_query_may_leak():
    assert leaks_gold_word("The Burmah [CITATION] cases were followed.", ("Burmah Shell Oil Storage",))


def test_a_generic_party_word_is_not_a_may_leak():
    assert not leaks_gold_word("The order of the State of Punjab was challenged.", ("State of Punjab",))


def test_only_a_whole_word_may_leak():
    assert not leaks_gold_word("Burmese law applies to this matter.", ("Burma Oil Company",))
