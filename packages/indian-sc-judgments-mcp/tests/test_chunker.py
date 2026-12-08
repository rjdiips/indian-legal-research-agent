"""The chunker is a pure function: cleaned text and paragraph offsets in, chunks out (ticket 07)."""

from indian_sc_judgments_mcp.search.chunk import MAX_WORDS, ParagraphSpan, chunk_judgment


def para(ordinal: int, number: int | None, start: int, end: int, opinion: int = 1) -> ParagraphSpan:
    return ParagraphSpan(ordinal=ordinal, number=number, opinion=opinion, start=start, end=end)


def test_one_chunk_for_each_numbered_paragraph():
    text = "Headnote words.\n1. First paragraph.\n2. Second paragraph."
    first, second = text.index("1."), text.index("2.")
    chunks = chunk_judgment(
        text, [para(1, 1, first, second), para(2, 2, second, len(text))]
    )

    assert [(c.paragraph, c.section, c.text) for c in chunks] == [
        (None, "headnote", "Headnote words."),
        (1, "body", "1. First paragraph."),
        (2, "body", "2. Second paragraph."),
    ]
    assert chunks[0].start == 0


def test_a_long_paragraph_splits_at_sentence_boundaries():
    sentences = [f"This is sentence number {i} with some words in it." for i in range(110)]
    body = " ".join(sentences)
    text = f"1. {body}"
    chunks = chunk_judgment(text, [para(1, 1, 0, len(text))])

    assert len(chunks) >= 3
    assert all(c.paragraph == 1 and c.section == "body" for c in chunks)
    assert all(len(c.text.split()) <= MAX_WORDS for c in chunks)
    assert all(c.text != text or len(text.split()) <= MAX_WORDS for c in chunks)
    # Every split ends with a sentence end, not in the middle of a word.
    assert all(c.text.rstrip().endswith(".") for c in chunks[:-1])
    assert sum(len(c.text.split()) for c in chunks) == len(text.split())


def test_every_chunk_has_offsets_that_give_back_its_text():
    text = "A headnote.\n1. First.\n2. " + " ".join(["Sentence here."] * 300)
    second = text.index("2.")
    chunks = chunk_judgment(text, [para(1, 1, text.index("1."), second), para(2, 2, second, len(text))])

    for chunk in chunks:
        assert text[chunk.start : chunk.end] == chunk.text
        assert chunk.ordinal > 0


def test_no_headnote_chunk_when_the_text_starts_with_a_numbered_paragraph():
    text = "1. Only paragraph."
    assert [c.section for c in chunk_judgment(text, [para(1, 1, 0, len(text))])] == ["body"]


def test_a_judgment_with_no_numbered_paragraph_is_one_body_chunk():
    text = "An unnumbered order of the Court, short and whole."
    chunks = chunk_judgment(text, [para(1, None, 0, len(text))])

    assert [(c.section, c.paragraph, c.text) for c in chunks] == [("body", None, text)]


def test_opinions_are_kept_on_the_chunks():
    text = "1. First opinion.\n2. Second opinion."
    second = text.index("2.")
    chunks = chunk_judgment(
        text, [para(1, 1, 0, second, opinion=1), para(2, 1, second, len(text), opinion=2)]
    )

    assert [c.opinion for c in chunks] == [1, 2]


def test_a_long_single_sentence_keeps_absolute_offsets_and_covers_the_paragraph():
    body = "First sentence is short. " + " ".join(f"word{i}" for i in range(500)) + "."
    text = "A headnote.\n" + body
    start = len("A headnote.\n")
    chunks = chunk_judgment(text, [para(1, 1, start, len(text))])

    body_chunks = [c for c in chunks if c.section == "body"]
    assert len(body_chunks) >= 2
    assert all(text[c.start : c.end] == c.text for c in chunks)
    assert body_chunks[0].start == start
    assert body_chunks[-1].end == len(text)
    assert " ".join(c.text for c in body_chunks).split() == body.split()


def test_no_chunk_has_an_empty_text():
    text = "   "
    assert chunk_judgment(text, [para(1, 1, 0, len(text))]) == []

