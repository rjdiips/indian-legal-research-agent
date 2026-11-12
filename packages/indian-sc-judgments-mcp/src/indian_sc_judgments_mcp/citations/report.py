"""The Resolution report (Day 3) and the Treatment report (Day 4) of a `cite` run (spec citations-day3-4).

`write_report` writes `<reports_dir>/citations-<snapshot_id[:12]>.md` from the `citations` and
`crosswalk` tables, over the Citations stamped with that Snapshot. Parse errors and dropped crosswalk
conflicts are not stored, so they come from the run's `CiteReport`. `write_treatment_report` writes
`<reports_dir>/treatments-<snapshot_id[:12]>.md`; Treatment sentence counts are not stored either, so
they also come from `CiteReport`. The reports have no timestamps, so a rerun gives the same files.
"""

from __future__ import annotations

from pathlib import Path

import psycopg

from indian_sc_judgments_mcp.citations import EXTRACTOR_VERSION
from indian_sc_judgments_mcp.citations.run import CiteReport

METHODS = ("string", "parallel", "crosswalk", "name", "supra", "short_name")
_LISTED = 50  # parse errors listed by path before truncating
# Supra mentions and Short names carry no string and no case name; their name is only in `raw`.
_MENTION = "reporter IS NULL AND case_name IS NULL"
_DECADE = "coalesce((extract(decade FROM j.decision_date) * 10)::int || 's', 'no date')"


def write_report(
    conn: psycopg.Connection, cited: CiteReport, reports_dir: Path, snapshot_id: str | None = None
) -> Path:
    """Report on Snapshot `snapshot_id`, or the latest one (by first fetch time)."""
    snapshot_id = snapshot_id or _latest(conn)

    def rows(sql: str) -> list[tuple]:
        return conn.execute(sql, {"s": snapshot_id}).fetchall()

    total, resolved, ambiguous = rows(
        "SELECT count(*), count(cited_path), count(*) FILTER (WHERE candidates > 1)"
        " FROM citations WHERE snapshot_id = %(s)s"
    )[0]
    (crosswalk,) = rows("SELECT count(*) FROM crosswalk")[0]
    by_category = rows(
        "SELECT category, count(*), count(cited_path) FROM citations WHERE snapshot_id = %(s)s"
        " GROUP BY 1 ORDER BY 1"
    )
    sc_total = next((n for c, n, _ in by_category if c == "supreme_court"), 0)
    methods = {
        m: (sc, n)
        for m, sc, n in rows(
            "SELECT method, count(*) FILTER (WHERE category = 'supreme_court'), count(*)"
            " FROM citations WHERE snapshot_id = %(s)s GROUP BY 1"
        )
    }
    errors = sorted(cited.errors.items())
    lines = [
        f"# Citation Resolution: Snapshot `{snapshot_id}`",
        "",
        f"Extractor version `{EXTRACTOR_VERSION}`. Citations of the Judgments cleaned under this Snapshot,"
        " resolved against all Judgments in the metadata.",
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
        "Case names, Supra mentions and Short names have no string, so their category is `unknown`.",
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
                " WHERE c.snapshot_id = %(s)s GROUP BY 1 ORDER BY 1"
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
                "SELECT CASE WHEN raw ILIKE '%%supra%%' THEN 'Supra mention' ELSE 'Short name' END,"
                f" count(*), count(cited_path) FROM citations WHERE snapshot_id = %(s)s AND {_MENTION}"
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
    """Report the pattern Treatments of the run on Snapshot `snapshot_id`, or the latest one."""
    snapshot_id = snapshot_id or _latest(conn)
    (overruled,) = conn.execute(
        "SELECT count(DISTINCT c.cited_path) FROM treatments t JOIN citations c ON c.id = t.citation_id"
        " WHERE t.label = 'overruled' AND t.source = 'pattern' AND c.snapshot_id = %s",
        [snapshot_id],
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
        "## Treatments of Resolved Citations",
        "",
        "Each Resolved Citation has one pattern Treatment. `neutral` means no Treatment sentence.",
        "",
        "| Label | Citations |",
        "|---|---|",
        *(
            f"| {label} | {n[label]} |"
            for label in ("followed", "distinguished", "doubted", "overruled", "neutral")
        ),
        "",
        "## Treatment sentences",
        "",
        "A sentence is linked when it names a case. A `multi_case` sentence names two or more distinct"
        " cases, so it gives no label.",
        "",
        "| | Count |",
        "|---|---|",
        f"| Treatment sentences | {sentences} |",
        f"| Linked to a case | {linked} ({_pct(linked, sentences)}) |",
        f"| multi_case sentences | {n['multi_case']} |",
        f"| Cited Judgments with an `overruled` Treatment | {overruled} |",
        "",
    ]
    reports_dir.mkdir(parents=True, exist_ok=True)
    out = reports_dir / f"treatments-{snapshot_id[:12]}.md"
    out.write_text("\n".join(lines))
    return out


def _latest(conn: psycopg.Connection) -> str:
    """The latest Snapshot, by first fetch time."""
    return conn.execute("SELECT snapshot_id FROM snapshots ORDER BY fetched_at DESC LIMIT 1").fetchone()[0]


def _pct(n: int, of: int) -> str:
    return f"{100 * n / of:.1f}%" if of else "–"
