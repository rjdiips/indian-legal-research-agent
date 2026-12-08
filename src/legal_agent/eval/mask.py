"""`legal-agent mask`: build the Masked cases of a Snapshot in Postgres (spec stories 5-11, 19-21).

One case per numbered Pinpoint paragraph (an Opinion and a number) that cites an earlier Judgment
with text. The Gold set is every distinct Resolved Cited Judgment of the paragraph that has text and a
Decision date strictly before the Citing Judgment's. Masking itself is `eval.masking.mask`.
"""

from __future__ import annotations

import hashlib
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import psycopg

from indian_sc_judgments_mcp.corpus.structure import clean_text_path
from legal_agent.db.corpus import snapshot_manifest
from legal_agent.eval.masking import MASKER_VERSION, Dropped, Gold, mask


@dataclass
class MaskReport:
    snapshot_id: str
    cases: int = 0
    gold_judgments: int = 0
    # Gold Judgments of the cases that masking dropped. They are not in `gold_judgments`.
    gold_dropped: int = 0
    # Cases lost to masking: leak_name, leak_citation, too_short.
    dropped: dict[str, int] = field(default_factory=lambda: dict.fromkeys(_DROPS, 0))
    # Cases left out because the Citing Judgment or a Gold Judgment has no Decision date.
    no_date_cases: int = 0
    # Cited Judgments (one per paragraph and Judgment) kept out of a Gold set.
    excluded: dict[str, int] = field(default_factory=lambda: {"cited_not_earlier": 0})


_DROPS = ("leak_name", "leak_citation", "too_short")


def case_id(citing_path: str, opinion: int, paragraph: int) -> str:
    return hashlib.sha256(f"{citing_path}|{opinion}|{paragraph}".encode()).hexdigest()[:32]


def mask_cases(conn: psycopg.Connection, *, data_home: Path, snapshot_id: str | None = None) -> MaskReport:
    snapshot_id = snapshot_id or snapshot_manifest(conn)["snapshot_id"]
    report = MaskReport(snapshot_id)
    rows: list[tuple] = []
    for citing_path, as_of, quality, links in _links_by_judgment(conn):
        text = clean_text_path(data_home, citing_path).read_text(encoding="utf-8")
        for (opinion, number), cited in links.items():
            gold = _gold(cited, as_of, report)
            if not gold:
                continue
            paragraph_text, spans = _paragraph(conn, citing_path, opinion, number, text)
            result = mask(
                paragraph_text,
                spans,
                Gold(
                    names=tuple(n for g in gold.values() for n in g["names"]),
                    citations=tuple(c for g in gold.values() for c in g["citations"]),
                ),
            )
            if isinstance(result, Dropped):
                report.dropped[result.reason] += 1
                report.gold_dropped += len(gold)
                continue
            rows.append(
                (
                    case_id(citing_path, opinion, number), citing_path, opinion, number, as_of,
                    result.query, sorted(gold), quality, snapshot_id, MASKER_VERSION,
                )
            )  # fmt: skip
            report.gold_judgments += len(gold)
    report.cases = len(rows)
    with conn.transaction():
        # `case_id` is stable across Snapshots (story 19), so an older run's row has the same primary
        # key. Rebuild the whole table: keeping another Snapshot's rows would collide or leave stale cases.
        conn.execute("DELETE FROM masked_cases")
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO masked_cases (case_id, citing_path, opinion, paragraph, as_of_date, query,"
                " gold, text_quality, snapshot_id, masker_version)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                rows,
            )
    return report


def _links_by_judgment(conn: psycopg.Connection):
    """(citing path, its Decision date, Text quality, {(opinion, number): [cited Judgment rows]}),
    for each Citing Judgment that has a Resolved Citation in a numbered paragraph."""
    cursor = conn.execute(
        "SELECT DISTINCT c.citing_path, c.opinion, c.paragraph, c.cited_path, j.decision_date,"
        " j.text_quality,"
        " k.decision_date, k.clean_text_sha256 IS NOT NULL, k.petitioner, k.respondent, k.citation"
        " FROM citations c JOIN judgments j ON j.path = c.citing_path"
        " JOIN judgments k ON k.path = c.cited_path"
        " WHERE c.paragraph IS NOT NULL AND c.cited_path IS NOT NULL"
        " ORDER BY c.citing_path, c.opinion, c.paragraph, c.cited_path"
    )
    current: str | None = None
    links: dict[tuple[int, int], list[tuple]] = defaultdict(list)
    head: tuple = ()
    for path, opinion, number, cited, as_of, quality, *rest in cursor:
        if current is not None and path != current:
            yield (*head, links)
            links = defaultdict(list)
        current, head = path, (path, as_of, quality)
        links[(opinion, number)].append((cited, *rest))
    if current is not None:
        yield (*head, links)


def _gold(cited: list[tuple], as_of, report: MaskReport) -> dict[str, dict]:
    gold: dict[str, dict] = {}
    no_date = False
    for path, decided, has_text, petitioner, respondent, citation in cited:
        if not has_text:
            continue  # counted in the report by decade of the Cited Judgment
        if as_of is None or decided is None:
            no_date = True
        elif decided >= as_of:
            report.excluded["cited_not_earlier"] += 1
        else:
            gold[path] = {
                "names": [n for n in (petitioner, respondent) if n],
                "citations": [citation] if citation else [],
            }
    if no_date:
        report.no_date_cases += 1
        return {}  # story 9: no date on the Citing or a Gold Judgment leaves out the whole case
    return gold


def _paragraph(
    conn: psycopg.Connection, path: str, opinion: int, number: int, text: str
) -> tuple[str, list[tuple[int, int]]]:
    """The paragraph's text and its Citation spans, as offsets into that text. A number that appears
    in several rows of one Opinion gives all of them, joined by a newline."""
    pieces: list[str] = []
    spans: list[tuple[int, int]] = []
    shift = 0
    rows = conn.execute(
        "SELECT char_start, char_end FROM paragraphs WHERE path = %s AND opinion = %s AND number = %s"
        " ORDER BY ordinal",
        [path, opinion, number],
    ).fetchall()
    for start, end in rows:
        pieces.append(text[start:end])
        spans += [
            (max(s, start) - start + shift, min(e, end) - start + shift)
            for s, e in conn.execute(
                "SELECT char_start, char_end FROM citations WHERE citing_path = %s AND opinion = %s"
                " AND paragraph = %s AND char_start < %s AND char_end > %s",
                [path, opinion, number, end, start],
            )
        ]
        shift += end - start + 1
    return "\n".join(pieces), spans
