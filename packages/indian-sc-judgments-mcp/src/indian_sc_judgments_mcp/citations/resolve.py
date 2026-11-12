"""Resolve citations to corpus judgments (Day 3), in SQL against `judgments` and `citations`.

Each method sets `cited_path` and `method` only when it finds exactly one Judgment. It records
the number of Judgments found in `candidates`, so more than one marks an Ambiguous citation.
Methods run over all Citations still Unresolved, against all Judgments in metadata, not only those
with text. A Citation never resolves to its own Judgment. The methods run in the order `string`,
`parallel`, `crosswalk`, `name`; each one fills only Citations the earlier ones left Unresolved.
Last, `short_names.resolve_by_link` copies these Resolutions to Supra mentions and Short names.
"""

from __future__ import annotations

import psycopg

from indian_sc_judgments_mcp.citations.extract import name_key

# Metadata `citation` is always `[YYYY] N S.C.R. P` or `[YYYY] SUPP. N S.C.R. P`.
_RESOLVE_BY_STRING = r"""
WITH scr AS (
    SELECT path, m[1]::int AS year, m[2] IS NOT NULL AS supp, m[3]::int AS volume, m[4]::int AS page
    FROM judgments, regexp_match(citation, '^\[(\d{4})\]\s*(SUPP\.\s*)?(\d+)?\s*S\.C\.R\.\s*(\d+)') AS m
    WHERE m IS NOT NULL
), insc AS (
    -- One key per neutral citation in case_id or nc_display, so the join below is an equality (hashable).
    SELECT path, upper(replace(k, ' ', '')) AS k FROM judgments, unnest(ARRAY[case_id, nc_display]) AS k
    WHERE k <> ''
), found AS (
    -- INSC: the neutral citation, spaces ignored and case folded on both sides.
    SELECT c.id, j.path, 1 AS tier
    FROM citations c JOIN insc j ON j.k = upper(replace(c.canon, ' ', ''))
    WHERE c.reporter = 'INSC' AND c.method IS NULL AND j.path <> c.citing_path
    UNION ALL
    -- SCR with a volume: year, Supp, volume and page. A Supp string matching no Supp volume is
    -- retried as an ordinary volume (tier 2), as in the data gate.
    SELECT c.id, s.path, CASE WHEN s.supp = c.supp THEN 1 ELSE 2 END
    FROM citations c JOIN scr s
      ON (s.year, s.volume, s.page) = (c.year, c.volume, c.page) AND (s.supp = c.supp OR c.supp)
    WHERE c.reporter = 'SCR' AND c.volume IS NOT NULL AND c.method IS NULL AND s.path <> c.citing_path
    UNION ALL
    -- SCR with no volume: year and page across all volumes.
    SELECT c.id, s.path, 1
    FROM citations c JOIN scr s ON (s.year, s.page) = (c.year, c.page)
    WHERE c.reporter = 'SCR' AND c.volume IS NULL AND c.method IS NULL AND s.path <> c.citing_path
), ranked AS (
    SELECT id, path, tier, min(tier) OVER (PARTITION BY id) AS top FROM found
), best AS (
    SELECT id, count(DISTINCT path) AS n, min(path) AS path FROM ranked WHERE tier = top GROUP BY id
)
UPDATE citations c
SET candidates = b.n,
    cited_path = CASE WHEN b.n = 1 THEN b.path END,
    method = CASE WHEN b.n = 1 THEN 'string' END
FROM best b
WHERE c.id = b.id
"""


def resolve_by_string(conn: psycopg.Connection) -> None:
    """`string`: an SCR or INSC string matched exactly against metadata."""
    conn.execute(_RESOLVE_BY_STRING)


# A group whose `string`-resolved strings name two Judgments is Ambiguous for its other strings.
_RESOLVE_BY_PARALLEL = """
WITH best AS (
    SELECT c.id, count(DISTINCT s.cited_path) AS n, min(s.cited_path) AS path
    FROM citations c JOIN citations s
      ON (s.citing_path, s.parallel_group) = (c.citing_path, c.parallel_group) AND s.method = 'string'
    WHERE c.method IS NULL
    GROUP BY c.id
)
UPDATE citations c
SET candidates = b.n,
    cited_path = CASE WHEN b.n = 1 THEN b.path END,
    method = CASE WHEN b.n = 1 THEN 'parallel' END
FROM best b
WHERE c.id = b.id
"""


def resolve_by_parallel(conn: psycopg.Connection) -> None:
    """`parallel`: a string in the same Parallel citation group as a `string`-resolved string.
    Name-only Citations have no group (NULL), so the join never matches them."""
    conn.execute(_RESOLVE_BY_PARALLEL)


# `name_keys` and `title_keys` are filled from Python, because party normalisation is Python.
_RESOLVE_BY_NAME = """
WITH best AS (
    SELECT n.id, count(DISTINCT t.path) AS n, min(t.path) AS path
    FROM name_keys n
    JOIN citations c ON c.id = n.id
    JOIN judgments citing ON citing.path = c.citing_path
    JOIN title_keys t ON t.key = n.key AND t.path <> c.citing_path AND t.decided <= citing.decision_date
    GROUP BY n.id
)
UPDATE citations c
SET candidates = b.n,
    cited_path = CASE WHEN b.n = 1 THEN b.path END,
    method = CASE WHEN b.n = 1 THEN 'name' END
FROM best b
WHERE c.id = b.id
"""


def resolve_by_name(conn: psycopg.Connection) -> None:
    """`name`: both parties of the case name match the parties of exactly one title (`name_key`),
    decided on or before the Citing Judgment. A case name has no year, so all years are searched.
    A Citation with no match keeps the candidate count an earlier method gave it."""
    titles = conn.execute("SELECT path, petitioner, respondent, title, decision_date FROM judgments")
    title_keys = [
        (path, key, decided)
        for path, petitioner, respondent, title, decided in titles
        # As in the data gate: the parties, or the title split on `versus` when a party is empty.
        if (key := name_key(f"{petitioner} v. {respondent}" if petitioner and respondent else title or ""))
    ]
    names = conn.execute("SELECT id, case_name FROM citations WHERE method IS NULL AND case_name IS NOT NULL")
    name_keys = [(id_, key) for id_, name in names if (key := name_key(name))]
    with conn.transaction():
        conn.execute("CREATE TEMP TABLE title_keys (path text, key text, decided date) ON COMMIT DROP")
        conn.execute("CREATE TEMP TABLE name_keys (id bigint, key text) ON COMMIT DROP")
        with conn.cursor() as cur:
            with cur.copy("COPY title_keys FROM STDIN") as copy:
                for row in title_keys:
                    copy.write_row(row)
            with cur.copy("COPY name_keys FROM STDIN") as copy:
                for row in name_keys:
                    copy.write_row(row)
        conn.execute(_RESOLVE_BY_NAME)
