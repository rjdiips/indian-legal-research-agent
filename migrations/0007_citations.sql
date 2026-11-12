-- Citations (PRD-004 Day 3, spec citations-day3-4). One row per mention of another decision in a
-- Judgment's cleaned text. `legal-agent cite` deletes and reinserts a Judgment's rows on each run,
-- so ids change between runs. Citation context is not stored: the offsets and the cleaned text file
-- give it, as for paragraphs (0005).

CREATE TABLE citations (
    id                 bigint   GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    citing_path        text     NOT NULL REFERENCES judgments (path) ON DELETE CASCADE,
    cited_path         text     REFERENCES judgments (path),  -- NULL when Unresolved
    raw                text     NOT NULL,                     -- the cleaned text between the offsets
    category           text     NOT NULL CHECK (category IN ('supreme_court', 'high_court', 'foreign', 'unknown')),
    reporter           text,                                  -- SCR, INSC, ...; NULL for a name or Supra mention
    canon              text,                                  -- normalised string: `[2013] 6 SCR 453`
    year               integer,
    supp               boolean  NOT NULL DEFAULT false,
    volume             integer,
    page               integer,
    method             text     CHECK (method IN ('string', 'parallel', 'crosswalk', 'name', 'supra', 'short_name')),
    candidates         integer,                               -- Judgments matched; > 1 = Ambiguous citation
    opinion            smallint NOT NULL,
    paragraph          integer,                               -- Pinpoint number; NULL outside a numbered paragraph
    char_start         integer  NOT NULL,
    char_end           integer  NOT NULL,
    parallel_group     integer,                               -- Citations of one Parallel citation share it
    case_name          text,                                  -- as written before the string
    cited_paragraph    text,                                  -- as written: `para 1159`
    cited_author       text,                                  -- as written: `per Sikri CJ`
    refers_to          bigint   REFERENCES citations (id) ON DELETE SET NULL,  -- a Supra mention's or Short name's earlier Citation
    snapshot_id        text     NOT NULL REFERENCES snapshots (snapshot_id),
    extractor_version  text     NOT NULL,
    CHECK (0 <= char_start AND char_start < char_end),
    CHECK ((cited_path IS NULL) = (method IS NULL))
);

CREATE INDEX citations_citing_idx ON citations (citing_path);
CREATE INDEX citations_cited_idx ON citations (cited_path);
