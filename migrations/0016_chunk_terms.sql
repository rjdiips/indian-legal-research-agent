-- Cached term frequencies (verification 1, fix 7). `chunk` rebuilds both tables with the chunks, using
-- the BM25 index's own tokenizer (`pdb.unicode_words`). BM25's `--max-terms` and `mask`'s distinctive
-- words read these rows, so neither scans every chunk on every query. `chunk_stats` holds the document
-- count for IDF.

CREATE TABLE chunk_terms (
    term  text    PRIMARY KEY,  -- one lowercase token, exactly as `pdb.unicode_words` splits it
    ndoc  integer NOT NULL      -- chunks whose text holds the term at least once
);

CREATE TABLE chunk_stats (
    total_documents bigint NOT NULL  -- one row: the number of chunks in the BM25 index
);
