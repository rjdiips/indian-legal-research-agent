"""The unknown-token share: 3+ letter tokens outside the fixed word list (ticket 18)."""

from legal_agent.parsing.text_quality import unknown_token_share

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
    assert unknown_token_share("The court held that the appeal must fail.", LEXICON) < 0.01


def test_ocr_noise_scores_high():
    assert unknown_token_share("t!ie Enginee1ing Si11g", LEXICON) >= 0.9


def test_tokens_shorter_than_three_letters_are_ignored():
    assert unknown_token_share("a b c", LEXICON) == 0.0


def test_punctuation_edges_do_not_hide_a_known_word():
    assert unknown_token_share("'The court,' held: the appeal!", LEXICON) < 0.01


def test_a_hyphenated_word_is_known_when_its_parts_are():
    assert unknown_token_share("self-defence", LEXICON) == 0.0


def test_empty_text_scores_zero():
    assert unknown_token_share("   ", LEXICON) == 0.0
