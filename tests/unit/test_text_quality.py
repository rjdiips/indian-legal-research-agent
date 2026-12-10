"""The text-quality measure: the share of 3+ letter tokens outside the fixed word list (ticket 18)."""

from legal_agent.parsing.text_quality import text_quality

LEXICON = {
    "the",
    "court",
    "held",
    "that",
    "appeal",
    "must",
    "fail",
    "self",
    "defence",
    "judgment",
}


def test_a_clean_sentence_scores_near_zero():
    assert text_quality("The court held that the appeal must fail.", LEXICON) < 0.01


def test_ocr_noise_scores_high():
    assert text_quality("t!ie Enginee1ing Si11g", LEXICON) >= 0.9


def test_tokens_shorter_than_three_letters_are_ignored():
    assert text_quality("a b c", LEXICON) == 0.0


def test_punctuation_edges_do_not_hide_a_known_word():
    assert text_quality("'The court,' held: the appeal!", LEXICON) < 0.01


def test_a_hyphenated_word_is_known_when_its_parts_are():
    assert text_quality("self-defence", LEXICON) == 0.0


def test_empty_text_scores_zero():
    assert text_quality("   ", LEXICON) == 0.0
