-- Masked cases (spec retrieval-evaluation, ticket 05): one per numbered Pinpoint paragraph that cites
-- an earlier Judgment with text. `legal-agent mask` deletes the whole table and inserts the Snapshot's
-- cases again in one transaction, because `case_id` is stable across Snapshots. Dropped cases are not
-- stored; the run counts them.

CREATE TABLE masked_cases (
    case_id         text    PRIMARY KEY,  -- hash of citing_path, opinion and paragraph: stable across reruns
    citing_path     text    NOT NULL REFERENCES judgments (path) ON DELETE CASCADE,
    opinion         integer NOT NULL,
    paragraph       integer NOT NULL,     -- Pinpoint number
    as_of_date      date    NOT NULL,     -- the Citing Judgment's Decision date; search sees only earlier ones
    query           text    NOT NULL,     -- the paragraph with every Citation span replaced by [CITATION]
    gold            text[]  NOT NULL CHECK (cardinality(gold) >= 1),  -- paths of the Gold Judgments
    text_quality    text,                 -- of the Citing Judgment
    snapshot_id     text    NOT NULL REFERENCES snapshots (snapshot_id),
    masker_version  text    NOT NULL
);

CREATE INDEX masked_cases_snapshot_idx ON masked_cases (snapshot_id);
