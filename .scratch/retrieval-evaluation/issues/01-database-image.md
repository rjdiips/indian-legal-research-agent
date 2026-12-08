# 01: ParadeDB image with pgvector and pg_search

**What to build:** Move `docker-compose.yml` and the test container from `pgvector/pgvector:pg17` to a pinned ParadeDB `-pg17` tag. Prove that the image does what the search needs. Amend ADR-0001. See the [spec](../spec.md), *Implementation Decisions* ("Database image", "Chunk text in Postgres").

**Blocked by:** none

**Status:** ready-for-agent

- [x] The tag is pinned to an exact version that ends in `-pg17`, not `latest`.
- [x] A test proves, in the test container: a `halfvec(1024)` column with an HNSW index and `hnsw.iterative_scan = relaxed_order`; a `pg_search` BM25 index on a text column; one BM25 query with a `decision_date <` filter that returns the right rows.
- [x] The existing database in `./data/pgdata` starts on the new image. Check the collation version warning, and run `REINDEX DATABASE` if Postgres asks for it. All existing tests pass.
- [x] ADR-0001 is amended: the image name, the AGPL-3.0 note, and chunk text in Postgres as an exception to "text stays in files".
