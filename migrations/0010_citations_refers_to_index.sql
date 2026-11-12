-- Index the link from a Supra mention or Short name to its earlier Citation.
-- `refers_to` has ON DELETE SET NULL, so each deleted Citation looks up the rows that refer to it.
-- With no index, that lookup scans the whole table, and a rerun of `cite` slows to hours.
-- IF NOT EXISTS: the index was first added by hand to the local database during a real run.

CREATE INDEX IF NOT EXISTS citations_refers_to_idx ON citations (refers_to);
