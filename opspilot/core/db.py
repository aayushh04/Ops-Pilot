"""Database engine and session helpers (SQLite by default, Postgres via DATABASE_URL)."""

from __future__ import annotations

import json
import warnings
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from sqlalchemy import create_engine, event, inspect
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SAWarning
from sqlalchemy.orm import Session, sessionmaker

from opspilot.core.config import get_settings

# SQLite stores Numeric as text/float; SQLAlchemy converts back to Decimal and warns.
# Amounts are 2-decimal rupee values, so this is safe for the demo.
warnings.filterwarnings("ignore", category=SAWarning, message=".*Decimal objects natively.*")

_engines: dict[str, Engine] = {}


def _json_default(obj: object) -> object:
    """JSON columns may receive Decimal / date values from rule functions."""
    if isinstance(obj, Decimal):
        return str(obj)
    if isinstance(obj, datetime | date):
        return obj.isoformat()
    raise TypeError(f"Not JSON serialisable: {type(obj).__name__}")


def _json_dumps(value: object) -> str:
    return json.dumps(value, default=_json_default, ensure_ascii=False)


def get_engine(url: str | None = None) -> Engine:
    url = url or get_settings().database_url
    if url not in _engines:
        if url.startswith("sqlite:///"):
            Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
            engine = create_engine(
                url, connect_args={"check_same_thread": False}, json_serializer=_json_dumps
            )

            @event.listens_for(engine, "connect")
            def _sqlite_pragmas(dbapi_conn, _record):  # pragma: no cover - trivial
                cur = dbapi_conn.cursor()
                cur.execute("PRAGMA foreign_keys=ON")
                cur.execute("PRAGMA journal_mode=WAL")
                cur.close()
        else:
            engine = create_engine(url, pool_pre_ping=True, json_serializer=_json_dumps)
        _engines[url] = engine
    return _engines[url]


def dispose_engine(url: str | None = None) -> None:
    url = url or get_settings().database_url
    eng = _engines.pop(url, None)
    if eng is not None:
        eng.dispose()


def session_factory(url: str | None = None) -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(url), expire_on_commit=False)


@contextmanager
def session_scope(url: str | None = None) -> Iterator[Session]:
    """Transactional scope: commit on success, roll back on error."""
    session = session_factory(url)()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def init_db(url: str | None = None, drop: bool = False) -> Engine:
    from opspilot.core import models  # noqa: F401  (register tables)
    from opspilot.core.models import Base

    engine = get_engine(url)
    if drop:
        Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    return engine


def db_is_initialised(url: str | None = None) -> bool:
    try:
        return inspect(get_engine(url)).has_table("clients")
    except Exception:
        return False
