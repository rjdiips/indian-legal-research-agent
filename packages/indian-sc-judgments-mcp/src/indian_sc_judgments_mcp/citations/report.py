"""The Resolution report (Day 3) and the Treatment report (Day 4) of a `cite` run (spec citations-day3-4).

Both reports have one scope: the whole `cite` run, that is every Judgment with cleaned text and every
Citation, Treatment and crosswalk entry stored after it, whatever Snapshot the cleaned text came from.
The Snapshot only names the file and the heading. `write_report` writes
`<reports_dir>/citations-<snapshot_id[:12]>.md` and `write_treatment_report` writes
`<reports_dir>/treatments-<snapshot_id[:12]>.md`. Counts come from SQL, except what is not stored:
Judgments parsed, parse errors, dropped crosswalk conflicts and Treatment sentence counts come from the
run's `CiteReport`. The reports have no timestamps, so a rerun gives the same files.
"""

from __future__ import annotations

from pathlib import Path

import psycopg

from indian_sc_judgments_mcp.citations import EXTRACTOR_VERSION, LABELS, METHODS
from indian_sc_judgments_mcp.citations.run import CiteReport
from indian_sc_judgments_mcp.treatment.patterns import _SIGNALS

# Strongest first: a pair's label is the strongest of its Treatments, as for a Citation in `by_citation`.
_STRENGTH = [*_SIGNALS, "neutral"]

_LISTED = 50  # parse errors listed by path before truncating
# Supra mentions and Short names carry no string and no case name; their name is only in `raw`.
_MENTION = "reporter IS NULL AND case_name IS NULL"
_DECADE = "coalesce((extract(decade FROM j.decision_date) * 10)::int || 's', 'no date')"


def write_report(
    conn: psycopg.Connection, cited: CiteReport, reports_dir: Path, snapshot_id: str | None = None
) -> Path:
    """Report on the whole run; the file is named by `snapshot_id`, or the latest Snapshot."""
    snapshot_id = snapshot_id or _latest(conn)

    def rows(sql: str) -> list[tuple]:
        return conn.execute(sql).fetchall()

    total, resolved, ambiguous = rows(
        "SELECT count(*), count(cited_path), count(*) FILTER (WHERE candidates > 1) FROM citations"
    )[0]
    (crosswalk,) = rows("SELECT count(*) FROM crosswalk")[0]
    by_category = rows("SELECT category, count(*), count(cited_path) FROM citations GROUP BY 1 ORDER BY 1")
    sc_total = next((n for c, n, _ in by_category if c == "supreme_court"), 0)
    methods = {
        m: (sc, n)
        for m, sc, n in rows(
            "SELECT method, count(*) FILTER (WHERE category = 'supreme_court'), count(*)"
            " FROM citations GROUP BY 1"
        )
    }
    errors = sorted(cited.errors.items())
    lines = [
        f"# Citation Resolution: Snapshot `{snapshot_id}`",
        "",
        f"Extractor version `{EXTRACTOR_VERSION}`. {_scope(conn)} Citations are resolved against all"
        " Judgments in the metadata.",
        "",
        "Known limit: a `string` match can be wrong when OCR damaged the string. The data gate found"
        " 5 of 373 string matches wrong against the case name written with them. No correction is applied.",
        "",
        "## Summary",
        "",
        "| | Count |",
        "|---|---|",
        f"| Judgments parsed | {cited.counts['judgments']} |",
        f"| Judgments with a parse error | {len(errors)} |",
        f"| Citations | {total} |",
        f"| Resolved | {resolved} ({_pct(resolved, total)}) |",
        f"| Ambiguous citations | {ambiguous} |",
        f"| Crosswalk entries | {crosswalk} |",
        f"| Crosswalk conflicts dropped | {cited.counts['crosswalk_dropped']} |",
        "",
        "## Resolution rate by Citation category",
        "",
        "The `supreme_court` rate covers citation strings only. Case names, Supra mentions and Short"
        " names have no string, so their category is `unknown`, even when they name a Supreme Court case.",
        "",
        "| Category | Citations | Resolved | Rate |",
        "|---|---|---|---|",
        *(f"| {c} | {n} | {r} | {_pct(r, n)} |" for c, n, r in by_category),
        f"| all | {total} | {resolved} | {_pct(resolved, total)} |",
        "",
        "## Resolution by method",
        "",
        "Share of the Citations in the column. Unresolved includes Ambiguous citations.",
        "",
        "| Method | supreme_court | All |",
        "|---|---|---|",
        *(
            f"| {label} | {sc} ({_pct(sc, sc_total)}) | {n} ({_pct(n, total)}) |"
            for label, (sc, n) in [
                *((m, methods.get(m, (0, 0))) for m in METHODS),
                ("Unresolved", methods.get(None, (0, 0))),
            ]
        ),
        "",
        "## Resolution rate by decade",
        "",
        "By the Citing Judgment's Decision date.",
        "",
        "| Decade | supreme_court Citations | Rate | All Citations | Rate |",
        "|---|---|---|---|---|",
        *(
            f"| {decade} | {sc} | {_pct(sc_r, sc)} | {n} | {_pct(r, n)} |"
            for decade, sc, sc_r, n, r in rows(
                f"SELECT {_DECADE}, count(*) FILTER (WHERE c.category = 'supreme_court'),"
                " count(c.cited_path) FILTER (WHERE c.category = 'supreme_court'),"
                " count(*), count(c.cited_path)"
                " FROM citations c JOIN judgments j ON j.path = c.citing_path"
                " GROUP BY 1 ORDER BY 1"
            )
        ),
        "",
        "## Supra mentions and Short names",
        "",
        "| Kind | Citations | Share of all | Resolved |",
        "|---|---|---|---|",
        *(
            f"| {kind} | {n} | {_pct(n, total)} | {r} |"
            for kind, n, r in rows(
                "SELECT CASE WHEN raw ILIKE '%supra%' THEN 'Supra mention' ELSE 'Short name' END,"
                f" count(*), count(cited_path) FROM citations WHERE {_MENTION}"
                " GROUP BY 1 ORDER BY 1 DESC"
            )
        ),
        "",
        "## Parse errors",
        "",
        *([f"- `{path}`: {error}" for path, error in errors[:_LISTED]] or ["None."]),
        *([f"- … and {len(errors) - _LISTED} more"] if len(errors) > _LISTED else []),
        "",
    ]
    reports_dir.mkdir(parents=True, exist_ok=True)
    out = reports_dir / f"citations-{snapshot_id[:12]}.md"
    out.write_text("\n".join(lines))
    return out


def write_treatment_report(
    conn: psycopg.Connection, cited: CiteReport, reports_dir: Path, snapshot_id: str | None = None
) -> Path:
    """Report the pattern Treatments of the whole run; the file is named by `snapshot_id`, or the latest."""
    snapshot_id = snapshot_id or _latest(conn)
    labels = dict(conn.execute("SELECT label, count(*) FROM treatments WHERE source = 'pattern' GROUP BY 1"))
    (overruled,) = conn.execute(
        "SELECT count(DISTINCT c.cited_path) FROM treatments t JOIN citations c ON c.id = t.citation_id"
        " WHERE t.label = 'overruled' AND t.source = 'pattern'"
    ).fetchone()
    n = cited.counts
    sentences, linked = n["treatment_sentences"], n["treatment_sentences_linked"]
    lines = [
        f"# Treatments: Snapshot `{snapshot_id}`",
        "",
        f"Extractor version `{EXTRACTOR_VERSION}`. These labels are pattern-only silver labels: signal words"
        " in the Citing Judgment's own sentences, with no model. This report does not measure their"
        " precision. Only the Day 8 audit measures it.",
        "",
        _scope(conn),
        "",
        "## Treatments of Resolved Citations",
        "",
        "Each Resolved Citation has one pattern Treatment. `neutral` means no Treatment sentence.",
        "",
        "| Label | Citations |",
        "|---|---|",
        *(f"| {label} | {labels.get(label, 0)} |" for label in LABELS),
        "",
        "## Treatment sentences",
        "",
        "A sentence is linked when it holds a Resolved Citation, so it names a Cited Judgment. A"
        " `multi_case` sentence names two or more distinct"
        " cases, so it gives no label.",
        "",
        "| | Count |",
        "|---|---|",
        f"| Treatment sentences | {sentences} |",
        f"| Linked to a case | {linked} ({_pct(linked, sentences)}) |",
        f"| multi_case sentences | {n['multi_case']} |",
        f"| Cited Judgments with an `overruled` Treatment | {overruled} |",
        "",
        *_headnote_section(conn, cited),
    ]
    reports_dir.mkdir(parents=True, exist_ok=True)
    out = reports_dir / f"treatments-{snapshot_id[:12]}.md"
    out.write_text("\n".join(lines))
    return out


def _headnote_section(conn: psycopg.Connection, cited: CiteReport) -> list[str]:
    """Headnote labels, apart from the pattern labels, and their agreement with them by pair."""
    headnote_rows = "FROM treatments t JOIN citations c ON c.id = t.citation_id WHERE t.source = 'headnote'"
    labels = {
        label: (n, pairs)
        for label, n, pairs in conn.execute(
            "SELECT t.label, count(*), count(DISTINCT (c.citing_path, c.cited_path))"
            f" {headnote_rows} GROUP BY 1"
        )
    }
    (overruled,) = conn.execute(
        f"SELECT count(DISTINCT c.cited_path) {headnote_rows} AND t.label = 'overruled'"
    ).fetchone()
    # The headnote and the body hold separate Citations of one case, so compare by (Citing, Cited) pair.
    agree = {
        (_STRENGTH[h - 1], _STRENGTH[p - 1]): n
        for h, p, n in conn.execute(
            "WITH pair AS (SELECT c.citing_path, c.cited_path, t.source,"
            " min(array_position(%s, t.label)) AS rank"
            " FROM treatments t JOIN citations c ON c.id = t.citation_id GROUP BY 1, 2, 3)"
            " SELECT h.rank, p.rank, count(*) FROM pair h JOIN pair p USING (citing_path, cited_path)"
            " WHERE h.source = 'headnote' AND p.source = 'pattern' GROUP BY 1, 2",
            [_STRENGTH],
        )
    }
    counts = cited.counts
    return [
        "## Headnote labels",
        "",
        "Headnote labels are editorial silver labels. The editor of the reporter wrote them after a list of"
        ' cases ("– overruled") or in a `Case Law Reference` table. The Citing Judgment did not write them.'
        " Thus this section keeps them apart from the pattern labels above."
        " This report does not measure their precision.",
        "",
        "Each Resolved case in a label's list has one `headnote` Treatment. A list and a table can label one"
        " case twice. Thus the table also counts distinct (Citing Judgment, Cited Judgment) pairs.",
        "",
        "| Label | Treatments | Pairs |",
        "|---|---|---|",
        *(f"| {label} | {n} | {pairs} |" for label in LABELS for n, pairs in [labels.get(label, (0, 0))]),
        "",
        "| | Count |",
        "|---|---|",
        f"| Judgments with a headnote label | {counts['headnote_judgments']} |",
        f"| Cited Judgments with a headnote `overruled` | {overruled} |",
        f"| Appeal outcomes, not labelled | {counts['appeal_outcomes']} |",
        f"| Headnote cases with no Resolved Citation | {counts['headnote_unresolved']} |",
        "",
        'An appeal outcome ("affirmed", "reversed", "set aside", "modified") is about the decision under'
        " appeal. It is not a Treatment of a precedent. Thus it gets no label.",
        "",
        "### Agreement with pattern labels",
        "",
        "Pairs with a headnote label. A pair's label is the strongest of its Treatments from that source"
        f" ({', '.join(_STRENGTH)}).",
        "",
        "| Headnote label | " + " | ".join(f"pattern {p}" for p in LABELS) + " |",
        "|---|" + "---|" * len(LABELS),
        *(f"| {h} | " + " | ".join(str(agree.get((h, p), 0)) for p in LABELS) + " |" for h in LABELS),
        "",
    ]


def _scope(conn: psycopg.Connection) -> str:
    """The reports' scope, with the Snapshots the cleaned text came from."""
    snapshots = ", ".join(
        f"`{s}`"
        for (s,) in conn.execute(
            "SELECT s.snapshot_id FROM snapshots s WHERE EXISTS"
            " (SELECT FROM citations c WHERE c.snapshot_id = s.snapshot_id) ORDER BY s.fetched_at"
        )
    )
    return (
        "Scope: the whole `cite` run, that is every Judgment with cleaned text and all their Citations,"
        f" from cleaned text of Snapshot(s) {snapshots or 'none'}."
    )


def _latest(conn: psycopg.Connection) -> str:
    """The latest Snapshot, by first fetch time."""
    return conn.execute("SELECT snapshot_id FROM snapshots ORDER BY fetched_at DESC LIMIT 1").fetchone()[0]


def _pct(n: int, of: int) -> str:
    return f"{100 * n / of:.1f}%" if of else "–"
