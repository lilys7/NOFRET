"""sync database sessions for celery workers."""

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool

from app.core.config import Settings, get_settings

_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None


def sync_database_url(url: str) -> str:
    return url.replace("postgresql+asyncpg://", "postgresql+psycopg://", 1)


def get_sync_engine(settings: Settings | None = None) -> Engine:
    global _engine, _session_factory
    if _engine is None:
        cfg = settings or get_settings()
        _engine = create_engine(sync_database_url(cfg.database_url), poolclass=NullPool)
        _session_factory = sessionmaker(_engine, expire_on_commit=False)
    return _engine


def get_sync_session_factory() -> sessionmaker[Session]:
    get_sync_engine()
    assert _session_factory is not None
    return _session_factory


@contextmanager
def sync_session() -> Iterator[Session]:
    factory = get_sync_session_factory()
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
