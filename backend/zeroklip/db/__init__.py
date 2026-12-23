"""Engine and sessions.

SQLite: WAL journal, foreign keys on, synchronous=FULL (durability matters more
than speed for a ledger). Write transactions start with BEGIN IMMEDIATE so a
request that reads and then writes cannot act on a stale snapshot: writers are
serialised from their first statement. PostgreSQL uses row locks instead
(SELECT ... FOR UPDATE on the rows that matter).
"""
from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker

_engine: Engine | None = None
_factory: sessionmaker[Session] | None = None


def _configure_sqlite(engine: Engine) -> None:
    @event.listens_for(engine, "connect")
    def _on_connect(dbapi_connection, _record):  # pragma: no cover - trivial
        dbapi_connection.isolation_level = None  # we emit BEGIN ourselves
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=FULL")
        cursor.execute("PRAGMA busy_timeout=15000")
        cursor.close()

    @event.listens_for(engine, "begin")
    def _on_begin(connection):  # pragma: no cover - trivial
        mode = connection.get_execution_options().get("zeroklip_begin", "DEFERRED")
        connection.exec_driver_sql(f"BEGIN {mode}")


def init_engine(url: str, echo: bool = False) -> Engine:
    global _engine, _factory
    if _engine is not None:
        _engine.dispose()
    # hide_parameters: an error message is logged, and the values in it can be names, ID numbers or password hashes
    if url.startswith("sqlite"):
        engine = create_engine(url, echo=echo, hide_parameters=True,
                               connect_args={"check_same_thread": False, "timeout": 15})
        _configure_sqlite(engine)
    else:
        engine = create_engine(url, echo=echo, hide_parameters=True, pool_pre_ping=True)
    _engine = engine
    _factory = sessionmaker(bind=engine, expire_on_commit=False, autoflush=True)
    return engine


def get_engine() -> Engine:
    if _engine is None:
        raise RuntimeError("database engine is not initialised")
    return _engine


def new_session(write: bool = False) -> Session:
    if _factory is None:
        raise RuntimeError("database engine is not initialised")
    session = _factory()
    if write and get_engine().dialect.name == "sqlite":
        session.connection(execution_options={"zeroklip_begin": "IMMEDIATE"})
    return session


@contextmanager
def session_scope(write: bool = True) -> Iterator[Session]:
    session = new_session(write=write)
    try:
        yield session
        if write:
            session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
