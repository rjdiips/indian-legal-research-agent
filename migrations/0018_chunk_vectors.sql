-- Chunk vectors in their own table, so `embed` never writes to `chunks` and never touches its BM25
-- index. A vector row exists only for a chunk that has one. The foreign key removes a vector when its
-- chunk is deleted; `chunk` deletes vectors whose text or chunker version changed.
--
-- `embed_model` and `chunker_version` record what made the vector. `embed` skips a chunk that already
-- has a vector for the current model and chunker version, so a model change or a chunker change makes
-- the chunk pending again.

CREATE TABLE chunk_vectors (
    chunk_id        text PRIMARY KEY REFERENCES chunks (chunk_id) ON DELETE CASCADE,
    embedding       halfvec(1024) NOT NULL,  -- bge-m3
    embed_model     text NOT NULL,           -- the model that made `embedding`
    chunker_version text NOT NULL            -- the chunker that made the chunk text
);

-- Move the vectors that the old `chunks.embedding` column holds. A vector without a model name
-- cannot be resumed and is left out; `embed` makes it again.
INSERT INTO chunk_vectors (chunk_id, embedding, embed_model, chunker_version)
SELECT chunk_id, embedding, embed_model, chunker_version
FROM chunks
WHERE embedding IS NOT NULL AND embed_model IS NOT NULL;

DROP INDEX IF EXISTS chunks_hnsw_idx;
ALTER TABLE chunks DROP COLUMN embedding, DROP COLUMN embed_model;

CREATE INDEX chunk_vectors_hnsw_idx ON chunk_vectors USING hnsw (embedding halfvec_cosine_ops)
    WITH (m = 16, ef_construction = 64);
