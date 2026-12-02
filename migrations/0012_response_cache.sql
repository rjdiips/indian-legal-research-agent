-- Response cache for LLM and decision-model calls (PRD-004 Ground rules, "Response cache").
-- The loaded LLM runs without a fixed seed, so replay reads stored outputs, not new calls.
-- `cache_key` is a hash of the model, the prompt or questions, and the input.
-- Postgres holds the cache, as ADR-0001 says for everything the app stores.

CREATE TABLE response_cache (
    cache_key   TEXT PRIMARY KEY,
    kind        TEXT NOT NULL CHECK (kind IN ('llm', 'decision_model')),
    model       TEXT NOT NULL,
    request     JSONB NOT NULL,
    response    JSONB NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
