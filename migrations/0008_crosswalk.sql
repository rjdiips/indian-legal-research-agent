-- Crosswalk (spec citations-day3-4): a Supreme Court SCC or AIR string (its `canon`) mapped to the
-- Judgment its Parallel citation groups resolve to. `legal-agent cite` rebuilds it in full on each
-- run. A string whose groups name different Judgments is left out and only counted in the report.

CREATE TABLE crosswalk (
    canon        text    PRIMARY KEY,                                  -- `[2014] 11 SCC 560`, `AIR 1964 SC 1810`
    path         text    NOT NULL REFERENCES judgments (path) ON DELETE CASCADE,
    chains       integer NOT NULL CHECK (chains > 0),                  -- Parallel citation groups that agree
    snapshot_id  text    NOT NULL REFERENCES snapshots (snapshot_id)
);
