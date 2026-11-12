"""The `cite` run: parse every cleaned Judgment, save its Citations, resolve them, then keep a pattern
Treatment for each Resolved Citation.

For each Judgment, its Citations and their Treatments are deleted and reinserted in one transaction,
so a rerun gives the same rows (ids aside). A Judgment that fails to parse (its cleaned file missing
or changed since clean-text) is recorded in the report, loses its old Citations and is skipped. Each
row is stamped with the Snapshot its cleaned text came from (`clean_snapshot_id`) and `EXTRACTOR_VERSION`.
"""

from __future__ import annotations

import hashlib
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import psycopg

from indian_sc_judgments_mcp.citations import EXTRACTOR_VERSION
from indian_sc_judgments_mcp.citations.crosswalk import build_crosswalk, resolve_by_crosswalk
from indian_sc_judgments_mcp.citations.extract import Parsed, parse_judgment
from indian_sc_judgments_mcp.citations.resolve import resolve_by_name, resolve_by_parallel, resolve_by_string
from indian_sc_judgments_mcp.citations.short_names import resolve_by_link
from indian_sc_judgments_mcp.corpus.parse import Opinion, Paragraph
from indian_sc_judgments_mcp.corpus.structure import clean_text_path
from indian_sc_judgments_mcp.treatment.patterns import by_citation

_INSERT = (
    "INSERT INTO citations (citing_path, raw, category, reporter, canon, year, supp, volume, page,"
    " opinion, paragraph, char_start, char_end, parallel_group, case_name, cited_paragraph, cited_author,"
    " candidates, snapshot_id, extractor_version)"
    " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id"
)


@dataclass
class CiteReport:
    counts: dict[str, int]
    errors: dict[str, str] = field(default_factory=dict)  # path -> error


def cite(conn: psycopg.Connection, *, data_home: Path) -> CiteReport:
    """Run on every cleaned Judgment. The caller applies the migrations first."""
    todo = conn.execute(
        "SELECT path, case_id, title, clean_text_sha256, clean_snapshot_id FROM judgments"
        " WHERE clean_text_sha256 IS NOT NULL ORDER BY path"
    ).fetchall()
    report = CiteReport(counts={})
    tally: Counter[str] = Counter()
    sentences: list[list[int]] = []  # the Citation ids inside each Treatment sentence that holds one
    for path, case_id, title, sha256, snapshot_id in todo:
        try:
            parsed = _parse(conn, data_home, path, case_id, title, sha256)
        except Exception as e:  # one bad Judgment must not stop the run
            report.errors[path] = f"{type(e).__name__}: {e}"
            parsed = Parsed([], [])
        else:
            tally["judgments"] += 1
            tally["citations"] += len(parsed.citations)
            tally["treatment_sentences"] += len(parsed.treatments)
            tally["multi_case"] += sum(t.label == "multi_case" for t in parsed.treatments)
        ids = _save(conn, path, snapshot_id, parsed)
        sentences += ([ids[i] for i in t.citations] for t in parsed.treatments if t.citations)
    resolve_by_string(conn)
    resolve_by_parallel(conn)
    crosswalk, dropped = build_crosswalk(conn)  # needs `string` and `parallel` done for every Judgment
    resolve_by_crosswalk(conn)
    resolve_by_name(conn)
    resolve_by_link(conn)  # copies the Resolutions above, so it runs last
    # Every Citation got a pattern Treatment when saved; only Resolved ones keep it.
    conn.execute(
        "DELETE FROM treatments t USING citations c"
        " WHERE t.citation_id = c.id AND c.cited_path IS NULL AND t.source = 'pattern'"
    )
    resolved = {i for (i,) in conn.execute("SELECT id FROM citations WHERE cited_path IS NOT NULL")}
    report.counts = {
        "judgments": tally["judgments"],
        "errors": len(report.errors),
        "citations": tally["citations"],
        "resolved": len(resolved),
        "crosswalk": crosswalk,
        "crosswalk_dropped": dropped,
        "multi_case": tally["multi_case"],
        "treatment_sentences": tally["treatment_sentences"],
        # Linked: the sentence holds a Resolved Citation, so it names a Cited Judgment.
        "treatment_sentences_linked": sum(any(i in resolved for i in ids) for ids in sentences),
    }
    return report


def _parse(
    conn: psycopg.Connection, data_home: Path, path: str, case_id: str | None, title: str | None, sha256: str
) -> Parsed:
    data = clean_text_path(data_home, path).read_bytes()
    if hashlib.sha256(data).hexdigest() != sha256:
        raise ValueError("cleaned text changed since clean-text; rerun clean-text")
    text = data.decode("utf-8")
    opinions = [
        Opinion(*row)
        for row in conn.execute(
            "SELECT number, author, char_start, char_end FROM opinions WHERE path = %s ORDER BY number",
            [path],
        )
    ]
    paragraphs = [
        Paragraph(ordinal, number, start, end, text[start:end], opinion)
        for ordinal, number, start, end, opinion in conn.execute(
            "SELECT ordinal, number, char_start, char_end, opinion FROM paragraphs WHERE path = %s"
            " ORDER BY ordinal",
            [path],
        )
    ]
    return parse_judgment(text, opinions, paragraphs, path=path, case_id=case_id, title=title)


def _save(conn: psycopg.Connection, path: str, snapshot_id: str, parsed: Parsed) -> list[int]:
    """Replace the Judgment's Citations and their pattern Treatments (which go with them). Returns the
    new Citation ids in the order of `parsed.citations`."""
    citations, labelled = parsed.citations, by_citation(parsed.treatments)
    rows = [
        (path, c.raw, c.category, c.reporter, c.canon, c.year, c.supp, c.volume, c.page, c.opinion,
         c.paragraph, c.start, c.end, c.group, c.case_name, c.cited_paragraph, c.cited_author,
         c.matches if c.matches and c.matches > 1 else None, snapshot_id, EXTRACTOR_VERSION)
        for c in citations
    ]  # fmt: skip
    with conn.transaction():
        conn.execute("DELETE FROM citations WHERE citing_path = %s", [path])
        with conn.cursor() as cur:
            cur.executemany(_INSERT, rows, returning=True)
            ids = []
            while rows:  # one result set per row
                ids.append(cur.fetchone()[0])
                if not cur.nextset():
                    break
            links = [(ids[c.refers_to], ids[i]) for i, c in enumerate(citations) if c.refers_to is not None]
            cur.executemany("UPDATE citations SET refers_to = %s WHERE id = %s", links)
            treatments = [
                (ids[i], t.label, EXTRACTOR_VERSION, t.start, t.end)
                if (t := labelled.get(i))
                else (ids[i], "neutral", EXTRACTOR_VERSION, None, None)
                for i in range(len(citations))
            ]
            cur.executemany(
                "INSERT INTO treatments (citation_id, label, source, version, char_start, char_end)"
                " VALUES (%s, %s, 'pattern', %s, %s, %s)",
                treatments,
            )
    return ids
