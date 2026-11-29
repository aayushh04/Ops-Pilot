"""Shared fixtures: one generated demo database (seed 42, 500 clients) per test session."""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

# Tests never touch data/opspilot.db and never call an LLM.
os.environ["LLM_PROVIDER"] = "none"


@pytest.fixture(scope="session")
def demo_db_url(tmp_path_factory: pytest.TempPathFactory) -> str:
    from opspilot.data_gen.generate import generate

    path: Path = tmp_path_factory.mktemp("db") / "demo.db"
    url = f"sqlite:///{path.as_posix()}"
    os.environ["DATABASE_URL"] = url
    generate(seed=42, n_clients=500, database_url=url)
    return url


@pytest.fixture()
def session(demo_db_url: str) -> Iterator[Session]:
    """A session whose changes are rolled back after each test."""
    from opspilot.core.db import get_engine

    engine = get_engine(demo_db_url)
    conn = engine.connect()
    trans = conn.begin()
    s = Session(bind=conn, expire_on_commit=False, join_transaction_mode="create_savepoint")
    try:
        yield s
    finally:
        s.close()
        trans.rollback()
        conn.close()
