-- Masked cases from Judgments with no numbered paragraphs (verification 1, fix 2). A case is either a
-- numbered Pinpoint paragraph (`source = 'paragraph'`) or a body chunk window (`source = 'window'`).
-- A window case has no paragraph number: its offsets into the cleaned text, and the window's start in
-- its `case_id`, identify it (spec story 19). `0013` is not edited because it is already applied.

ALTER TABLE masked_cases ALTER COLUMN paragraph DROP NOT NULL;
ALTER TABLE masked_cases
    ADD COLUMN source text NOT NULL DEFAULT 'paragraph'
        CHECK (source IN ('paragraph', 'window')),
    ADD COLUMN window_start integer,  -- offsets into the cleaned text of the Citing Judgment
    ADD COLUMN window_end integer;

ALTER TABLE masked_cases ADD CONSTRAINT masked_cases_place_check CHECK (
    (source = 'paragraph' AND paragraph IS NOT NULL AND window_start IS NULL AND window_end IS NULL)
    OR (source = 'window' AND paragraph IS NULL AND window_start IS NOT NULL AND window_end IS NOT NULL)
);
