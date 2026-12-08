-- Chunks and their indexes (spec retrieval-evaluation, tickets 07-11). One row for each searchable
-- piece of a Judgment: a numbered Pinpoint paragraph (split when long), or the headnote. The text is
-- in Postgres because the BM25 index needs it (ADR-0001); the offsets still point into the cleaned
-- file. `legal-agent chunk` rebuilds the table and keeps a vector whose text and chunker version did
-- not change. `embed` builds the HNSW index at the end of its first complete run.

CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_search CASCADE;

CREATE TABLE chunks (
    chunk_id       text    PRIMARY KEY,  -- hash of path, opinion, paragraph, section and offsets
    path           text    NOT NULL REFERENCES judgments (path) ON DELETE CASCADE,
    opinion        smallint NOT NULL,
    ordinal        integer NOT NULL,     -- order inside the Judgment: 1, 2, ...
    paragraph      integer,              -- Pinpoint number; NULL for the headnote or a whole unnumbered text
    section        text    NOT NULL CHECK (section IN ('headnote', 'body')),
    char_start     integer NOT NULL,     -- offsets into the cleaned text
    char_end       integer NOT NULL,
    text           text    NOT NULL,
    decision_date  date,                 -- copied from the Judgment; the strict date filter reads it
    section_keys   text[]  NOT NULL DEFAULT '{}',  -- `crpc-1973:438`, for the exact-match channel
    embedding      halfvec(1024),        -- bge-m3; NULL until `embed`
    embed_model    text,                 -- the model that made `embedding`
    chunker_version text   NOT NULL,
    snapshot_id    text    NOT NULL REFERENCES snapshots (snapshot_id),
    CHECK (0 <= char_start AND char_start < char_end)
);

CREATE INDEX chunks_snapshot_idx ON chunks (snapshot_id);
CREATE INDEX chunks_path_idx ON chunks (path);
CREATE INDEX chunks_decision_date_idx ON chunks (decision_date);
CREATE INDEX chunks_section_keys_idx ON chunks USING gin (section_keys);
-- True BM25 with IDF. `key_field` is a deprecated but accepted alias in ParadeDB 0.27.
CREATE INDEX chunks_bm25_idx ON chunks USING bm25 (chunk_id, text) WITH (key_field = 'chunk_id');
