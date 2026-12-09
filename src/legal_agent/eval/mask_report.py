"""`reports/masked-<snapshot_id[:12]>.md`: what the Masked cases hold and what was left out (story 22).

No timestamps, and samples are chosen by hash, so two runs on one Snapshot give the same file.
"""

from __future__ import annotations

import statistics
from pathlib import Path

import psycopg

from legal_agent.eval.mask import MaskReport
from legal_agent.eval.masking import MASKER_VERSION

_DECADE = "coalesce((extract(decade FROM {col}) * 10)::int || 's', 'no date')"
# A paragraph number or a judge's name right after a marker: `para 1159`, `per Sikri CJ`.
_PINPOINT = r"\[CITATION\][,\s]*(?:(?:paras?\.?|paragraphs?)\s*\d|per\s+[A-Z])"
# Most exact first: a Gold Judgment cited several ways in one paragraph counts under the best.
_METHODS = ("string", "parallel", "crosswalk", "name", "short_name", "supra")
_SAMPLES = 5


def write_masked_report(conn: psycopg.Connection, mask_report: MaskReport, reports_dir: Path) -> Path:
    s = mask_report.snapshot_id

    def rows(sql: str, **params: object) -> list[tuple]:
        return conn.execute(sql, {**params, "s": s}).fetchall()

    queries = [q for (q,) in rows("SELECT query FROM masked_cases WHERE snapshot_id = %(s)s")]
    words = sorted(len(q.split()) for q in queries)
    p95 = words[min(len(words) - 1, int(0.95 * len(words)))] if words else 0
    median = statistics.median(words) if words else 0
    (pinpoint,) = rows(
        "SELECT count(*) FROM masked_cases WHERE snapshot_id = %(s)s AND query ~ %(re)s", re=_PINPOINT
    )[0]
    gold_by_decade = rows(
        f"SELECT {_DECADE.format(col='k.decision_date')}, count(*) FROM masked_cases m"
        " CROSS JOIN LATERAL unnest(m.gold) g(path) JOIN judgments k ON k.path = g.path"
        " WHERE m.snapshot_id = %(s)s GROUP BY 1 ORDER BY 1"
    )
    by_method = rows(
        "SELECT method, count(*) FROM ("
        " SELECT DISTINCT ON (m.case_id, g.path) c.method"
        " FROM masked_cases m CROSS JOIN LATERAL unnest(m.gold) AS g(path)"
        " JOIN citations c ON c.citing_path = m.citing_path AND c.opinion = m.opinion"
        "   AND c.cited_path = g.path"
        "   AND ((m.source = 'paragraph' AND c.paragraph = m.paragraph)"
        "        OR (m.source = 'window' AND c.char_start >= m.window_start"
        "            AND c.char_start < m.window_end))"
        " WHERE m.snapshot_id = %(s)s"
        " ORDER BY m.case_id, g.path, array_position(%(order)s::text[], c.method)"
        ") t GROUP BY method ORDER BY count(*) DESC, method",
        order=list(_METHODS),
    )
    (unnumbered_total,) = rows(
        "SELECT count(*) FROM citations WHERE paragraph IS NULL AND cited_path IS NOT NULL"
    )[0]
    (before_first,) = rows(
        "WITH first AS (SELECT path, min(char_start) AS start FROM paragraphs"
        " WHERE number IS NOT NULL GROUP BY path)"
        " SELECT count(*) FROM citations c JOIN first f ON f.path = c.citing_path"
        " WHERE c.paragraph IS NULL AND c.cited_path IS NOT NULL AND c.char_start < f.start"
    )[0]
    (no_numbered,) = rows(
        "SELECT count(*) FROM citations c WHERE c.paragraph IS NULL AND c.cited_path IS NOT NULL"
        " AND NOT EXISTS (SELECT 1 FROM paragraphs p WHERE p.path = c.citing_path AND p.number IS NOT NULL)"
    )[0]
    no_text_by_decade = rows(
        f"SELECT {_DECADE.format(col='k.decision_date')}, count(*) FROM ("
        " SELECT DISTINCT c.citing_path, c.opinion, c.paragraph, c.cited_path"
        " FROM citations c WHERE c.cited_path IS NOT NULL"
        " AND (c.paragraph IS NOT NULL OR NOT EXISTS"
        "   (SELECT 1 FROM paragraphs p WHERE p.path = c.citing_path AND p.number IS NOT NULL))) l"
        " JOIN judgments k ON k.path = l.cited_path WHERE k.clean_text_sha256 IS NULL GROUP BY 1 ORDER BY 1"
    )
    samples = rows(
        "SELECT m.case_id, m.query, m.gold, m.citing_path, m.paragraph, m.source, m.window_start"
        " FROM masked_cases m WHERE m.snapshot_id = %(s)s ORDER BY md5(m.case_id) LIMIT %(n)s",
        n=_SAMPLES,
    )

    def table(head: tuple[str, str], data: list[tuple]) -> list[str]:
        return [f"| {head[0]} | {head[1]} |", "|---|---|", *(f"| {a} | {b} |" for a, b in data), ""]

    sizes = rows(
        "SELECT least(cardinality(gold), 4), count(*) FROM masked_cases WHERE snapshot_id = %(s)s"
        " GROUP BY 1 ORDER BY 1"
    )
    lines = [
        f"# Masked retrieval cases: Snapshot `{s}`",
        "",
        f"Masker version {MASKER_VERSION}. Decades are by Decision date.",
        "",
        "## Cases",
        "",
        *table(
            ("", "Count"),
            [("Cases", mask_report.cases), ("Gold Judgments", mask_report.gold_judgments)],
        ),
        "Gold set size (4 means 4 or more):",
        "",
        *table(("Gold set size", "Cases"), [(("4+" if n == 4 else n), c) for n, c in sizes]),
        "## Left out",
        "",
        "Cases left out:",
        "",
        *table(
            ("Reason", "Cases"),
            [*mask_report.dropped.items(), ("no_date", mask_report.no_date_cases)],
        ),
        "`no_date` means the Citing Judgment or a Gold Judgment has no Decision date.",
        "`leak_name` by part:",
        "",
        *table(
            ("Part", "Cases"),
            [
                (
                    "Whole name",
                    mask_report.dropped["leak_name"]
                    - mask_report.dropped_by_word
                    - mask_report.dropped_by_near_marker,
                ),
                ("Distinctive word", mask_report.dropped_by_word),
                ("Near marker", mask_report.dropped_by_near_marker),
            ],
        ),
        f"Gold Judgments in the {sum(mask_report.dropped.values())} cases dropped after masking:"
        f" {mask_report.gold_dropped}. The Gold Judgments above are only those of kept cases.",
        "",
        "Cited Judgments kept out of a Gold set (one per paragraph and Judgment). `cited_not_earlier` is a"
        " Resolution error: a Judgment cannot cite a later one.",
        "",
        *table(("Reason", "Cited Judgments"), list(mask_report.excluded.items())),
        "Resolved Citations outside the numbered paragraphs (a paragraph case never uses them):",
        "",
        *table(
            ("Place", "Resolved Citations"),
            [
                ("Before the first numbered paragraph (headnote, `Case Law Reference` lists)", before_first),
                (
                    "In the unnumbered block of Judgments with no numbered paragraphs (window cases)",
                    no_numbered,
                ),
                ("Elsewhere without a paragraph number", unnumbered_total - before_first - no_numbered),
            ],
        ),
        f"Of the unnumbered block, {mask_report.before_start_line} Resolved Citations fall before the"
        " judgment-start line and give no window case.",
        f"Judgments with no numbered paragraphs: {mask_report.unnumbered_with_start} with a"
        f" judgment-start line, {mask_report.unnumbered_without_start} without (all their windows are"
        " kept).",
        "",
        "Cited Judgments without text (one per paragraph and Judgment, or one per Judgment with no"
        " numbered paragraphs), by decade of the Cited Judgment:",
        "",
        *table(("Decade", "Cited Judgments without text"), no_text_by_decade),
        "## Cases by source",
        "",
        *table(
            ("Source", "Cases"),
            rows(
                "SELECT source, count(*) FROM masked_cases WHERE snapshot_id = %(s)s"
                " GROUP BY source ORDER BY source"
            ),
        ),
        "## Cases by decade of the Citing Judgment",
        "",
        *table(
            ("Decade", "Cases"),
            rows(
                f"SELECT {_DECADE.format(col='as_of_date')}, count(*) FROM masked_cases"
                " WHERE snapshot_id = %(s)s GROUP BY 1 ORDER BY 1"
            ),
        ),
        "## Cases by Text quality of the Citing Judgment",
        "",
        *table(
            ("Text quality", "Cases"),
            rows(
                "SELECT coalesce(text_quality, 'unknown'), count(*) FROM masked_cases"
                " WHERE snapshot_id = %(s)s GROUP BY 1 ORDER BY 1 DESC"
            ),
        ),
        "## Gold Judgments",
        "",
        "By decade of the Gold Judgment:",
        "",
        *table(("Decade", "Gold Judgments"), gold_by_decade),
        "By resolution method (the most exact one in the paragraph):",
        "",
        *table(("Method", "Gold Judgments"), by_method),
        "## Queries",
        "",
        *table(
            ("Words per query", "Value"),
            [("Median", f"{median:g}"), ("95th percentile", p95)],
        ),
        f"Cases whose query keeps pinpoint text after a marker (`para 1159, per Sikri CJ`): {pinpoint}.",
        "",
        f"## Sample cases ({_SAMPLES}, chosen by hash)",
        "",
    ]
    for case_id, query, gold, citing, paragraph, source, window_start in samples:
        titles = [
            t or p
            for p, t in rows(
                "SELECT path, title FROM judgments WHERE path = ANY(%(g)s) ORDER BY path", g=gold
            )
        ]
        place = f"paragraph {paragraph}" if source == "paragraph" else f"window from {window_start}"
        lines += [
            f"### `{case_id}` ({citing}, {place})",
            "",
            _quote(query),
            "",
            "Gold: " + "; ".join(titles),
            "",
        ]
    reports_dir.mkdir(parents=True, exist_ok=True)
    out = reports_dir / f"masked-{s[:12]}.md"
    out.write_text("\n".join(lines))
    return out


def _quote(query: str, limit: int = 1_000) -> str:
    """A bounded blockquote: cap very long paragraphs and prefix every line, so a newline in a
    multi-row paragraph keeps the Markdown quote."""
    text = query if len(query) <= limit else query[:limit].rstrip() + "…"
    return "\n".join(f"> {line}" for line in text.splitlines())
