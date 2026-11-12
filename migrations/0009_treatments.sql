-- Treatments (PRD-004 Day 4, spec citations-day3-4): what a Citing Judgment itself does with the case
-- a Citation names (ADR-0004). `legal-agent cite` gives each Resolved Citation one `pattern` row; the
-- rows go with their Citation, so a rerun rebuilds them. A `multi_case` sentence gets no row.

CREATE TABLE treatments (
    id           bigint  GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    citation_id  bigint  NOT NULL REFERENCES citations (id) ON DELETE CASCADE,
    label        text    NOT NULL CHECK (label IN ('followed', 'distinguished', 'doubted', 'overruled', 'neutral')),
    source       text    NOT NULL CHECK (source IN ('pattern', 'decision_model', 'human')),
    probability  real    CHECK (probability BETWEEN 0 AND 1),  -- NULL for patterns
    version      text    NOT NULL,                             -- extractor or model version
    char_start   integer,                                      -- the Treatment sentence in the cleaned text;
    char_end     integer,                                      -- NULL when it has none (`neutral`)
    CHECK ((char_start IS NULL) = (char_end IS NULL)),
    CHECK (char_start < char_end),
    UNIQUE (citation_id, source)
);
