"""SCC/AIR to SCR crosswalk from Parallel citation groups across the whole corpus (Day 3).

A Supreme Court SCC or AIR string resolved by `parallel` shares its group with a `string`-resolved
string, so the group tells which Judgment the SCC or AIR string names. When groups disagree on the
Judgment for one string, the string is dropped from the crosswalk and counted.
"""

from __future__ import annotations

import psycopg

# Rows are keyed on `canon`. The Snapshot is the newest one among the agreeing groups' Citations.
_BUILD = """
WITH seen AS (
    SELECT canon, count(DISTINCT cited_path) AS judgments, min(cited_path) AS path,
           count(DISTINCT (citing_path, parallel_group)) AS chains, max(snapshot_id) AS snapshot_id
    FROM citations
    WHERE method = 'parallel' AND reporter IN ('SCC', 'AIR') AND category = 'supreme_court'
    GROUP BY canon
), kept AS (
    INSERT INTO crosswalk (canon, path, chains, snapshot_id)
    SELECT canon, path, chains, snapshot_id FROM seen WHERE judgments = 1
    RETURNING 1
)
SELECT (SELECT count(*) FROM kept), (SELECT count(*) FROM seen WHERE judgments > 1)
"""

_RESOLVE = """
UPDATE citations c
SET candidates = 1, cited_path = x.path, method = 'crosswalk'
FROM crosswalk x
WHERE c.canon = x.canon AND c.method IS NULL AND c.reporter IN ('SCC', 'AIR')
  AND c.category = 'supreme_court' AND x.path <> c.citing_path
"""


def build_crosswalk(conn: psycopg.Connection) -> tuple[int, int]:
    """Rebuild the crosswalk in full. Returns (entries kept, conflicting strings dropped)."""
    with conn.transaction():
        conn.execute("DELETE FROM crosswalk")
        return conn.execute(_BUILD).fetchone()


def resolve_by_crosswalk(conn: psycopg.Connection) -> None:
    """`crosswalk`: an Unresolved Supreme Court SCC or AIR string found in the crosswalk."""
    conn.execute(_RESOLVE)
