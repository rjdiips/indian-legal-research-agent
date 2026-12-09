-- The date filter inside the BM25 index (verification 1, fix 6). With `decision_date` in the index,
-- Postgres pushes `decision_date < as_of_date` into the ParadeDB scan (a `range` clause in the Tantivy
-- query). Without it, a long OR query scores almost every chunk and the filter runs afterwards.

DROP INDEX IF EXISTS chunks_bm25_idx;
CREATE INDEX chunks_bm25_idx ON chunks USING bm25 (chunk_id, text, decision_date)
    WITH (key_field = 'chunk_id');
