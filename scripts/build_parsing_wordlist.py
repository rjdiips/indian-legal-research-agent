"""Build the fixed word list for the parsing comparison's text-quality measure (ticket 18).

Inputs:
- a standard English word list (`/usr/share/dict/american-english` on this machine, the Debian
  `wamerican` package);
- the 20,000 most frequent word tokens of the `born_digital` Judgments' chunks, so legal and Indian
  names and terms count as words.

Only tokens of at least three letters are kept, lowercased. The output has one word per line and a
short comment header. Run: `uv run python scripts/build_parsing_wordlist.py`.
"""

from __future__ import annotations

import argparse
import re
from collections import Counter
from pathlib import Path

import psycopg

from legal_agent.parsing.text_quality import WORDLIST_PATH

DAILY_LIMIT = 20_000
_ALPHA = re.compile(r"[^\W\d_]{3,}", re.UNICODE)


def _standard_words(path: Path) -> set[str]:
    words: set[str] = set()
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        word = line.strip().lower()
        if word.isalpha() and len(word) >= 3:
            words.add(word)
    return words


def _corpus_words(dsn: str, limit: int) -> list[tuple[str, int]]:
    counts: Counter[str] = Counter()
    with psycopg.connect(dsn) as conn, conn.cursor(name="born_digital_chunks") as cur:
        cur.itersize = 5_000
        cur.execute(
            "SELECT c.text FROM chunks c JOIN judgments j ON j.path = c.path"
            " WHERE j.text_quality = 'born_digital'"
        )
        for (text,) in cur:
            counts.update(match.group().lower() for match in _ALPHA.finditer(text))
    return counts.most_common(limit)


def build(standard: Path, dsn: str, out: Path) -> tuple[int, int]:
    base = _standard_words(standard)
    corpus = _corpus_words(dsn, DAILY_LIMIT)
    words = sorted(base | {word for word, _count in corpus})
    header = [
        "# The parsing comparison's text-quality word list (ticket 18).",
        f"# Standard English: {standard} (Debian wamerican), alphabetic words of 3+ letters.",
        f"# Corpus: the {len(corpus):,} most frequent word tokens of 3+ letters in born_digital chunks.",
        f"# {len(words):,} words. Rebuild: uv run python scripts/build_parsing_wordlist.py",
    ]
    out.write_text("\n".join([*header, *words]) + "\n", encoding="utf-8")
    return len(base), len(corpus)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--standard", type=Path, default=Path("/usr/share/dict/american-english"))
    parser.add_argument(
        "--database-url",
        default="postgresql://legal:legal@localhost:5440/legal",
    )
    parser.add_argument("--out", type=Path, default=WORDLIST_PATH)
    args = parser.parse_args(argv)
    base, corpus = build(args.standard, args.database_url, args.out)
    print(f"wrote {args.out}: {base:,} standard words + {corpus:,} corpus words")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
