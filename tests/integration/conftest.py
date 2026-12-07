import os
import sys
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
from testcontainers.community.postgres import PostgresContainer

# Share the package's in-memory fake bucket (`fake_bucket.FakeBucket`) with these tests.
sys.path.insert(0, str(Path(__file__).parents[2] / "packages" / "indian-sc-judgments-mcp" / "tests"))


@pytest.fixture(scope="session")
def postgres_url() -> Iterator[str]:
    # Escape hatch when Docker cannot start containers: a throwaway database that may be wiped.
    if override := os.environ.get("TEST_DATABASE_URL"):
        yield override
        return
    # Throwaway data: skip fsync so initdb and tests don't wait on a busy disk.
    container = (
        PostgresContainer("paradedb/paradedb:0.27.1-pg17", driver=None)
        .with_env("POSTGRES_INITDB_ARGS", "--no-sync")
        .with_command("postgres -c fsync=off -c synchronous_commit=off -c full_page_writes=off")
    )
    with container as pg:
        yield pg.get_connection_url()


@pytest.fixture
def conn(postgres_url: str) -> Iterator[psycopg.Connection]:
    """A connection to an empty database (every table dropped after each test)."""
    with psycopg.connect(postgres_url, autocommit=True) as c:
        yield c
        c.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
