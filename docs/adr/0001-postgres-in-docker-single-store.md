---
Status: accepted
---

# Postgres in Docker is the single store for the whole app

Postgres 17 with pgvector and pg_search holds everything the app stores: corpus (Snapshots, Judgments, paragraphs), citation graph, treatments, vectors, keyword indexes, LangGraph checkpoints and the LLM and decision-model response cache. We won't add DuckDB or SQLite stores, or switch stores later in the project. Postgres runs from the pinned `paradedb/paradedb:0.27.1-pg17` image through `docker-compose.yml`. Integration tests use a throwaway testcontainers Postgres. This keeps `gpu4090` and `laptop4060` on the same version and extensions, and keeps them apart from the Postgres 13 already installed on the host. The schema is plain numbered SQL in `migrations/`, with no ORM.

Corpus text is the main exception (spec decision 7): raw text, cleaned text and offset maps are files on disk under `DATA_DIR`, one per Judgment. Postgres holds their metadata, paragraph offsets and text hashes, not the text.

Package code may use Postgres directly. The published MCP server (PRD-004 G7) also uses Postgres, so we don't keep a storage-agnostic layer for it. Pure text parsing (one Judgment's text in, records out) stays free of the database, so golden tests can run on committed texts with no Postgres.

Amended 2026-11-12: this paragraph first said the package's `corpus/` code stays storage-agnostic and only `legal_agent` writes to Postgres. The Day 1–2 corpus code still works that way and is not refactored. From Days 3–4 on, a feature's SQL lives with its logic in the package, and `legal_agent` only wires it into the CLI.

Amended 2026-12-07: chunk text in Postgres is an exception to "text stays in files". The `chunks` table stores each chunk's text, because the `pg_search` BM25 index needs the text in a column. Offsets into the cleaned text stay too, so a pinpoint can be traced to the file.

Amended 2026-12-07: the image moved from `pgvector/pgvector:pg17` to `paradedb/paradedb:0.27.1-pg17` (pinned; `latest` is pg18). It carries both pgvector and `pg_search`, which gives true BM25 (with IDF) next to the date filter in one SQL query. `pg_search` loads only from `shared_preload_libraries`; an existing data directory keeps the old config, so `docker-compose.yml` sets `shared_preload_libraries=pg_search,pg_cron,pg_stat_statements` on every start. ParadeDB and `pg_search` are AGPL-3.0. That covers the database server we run, not the MIT package that connects to it over SQL. The image is built on Debian trixie, so after switching an existing data directory, check for the collation version warning and run `REINDEX DATABASE` if Postgres asks for it.

## Considered options

- **DuckDB as the single store:** it needs no server. But there's no LangGraph checkpoint saver for it, so checkpoints would need a second database (SQLite). It allows only one writer at a time, so the API can't serve while an ingest runs. And its saved vector index is experimental.
- **Postgres installed directly on each machine:** no Docker. But pgvector has to be installed by hand and kept in step on both machines, and tests would share a long-lived database instead of starting clean.

## Consequences

- Docker must be running to use the app or run integration tests (`make db-up`).
- Users of the published MCP server need Postgres too.
