-- Headnote labels (ticket 11): the editor's labels after a list of cases and in `Case Law Reference`
-- tables. They are not the Citing Judgment's own act (ADR-0004), so they get their own `source`.
-- `legal-agent cite` gives each Resolved case of a label's list one `headnote` row.

ALTER TABLE treatments
    DROP CONSTRAINT treatments_source_check,
    ADD CONSTRAINT treatments_source_check
        CHECK (source IN ('pattern', 'headnote', 'decision_model', 'human'));
