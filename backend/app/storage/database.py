"""SQLAlchemy engine/session wiring for the session store.

Default backend is SQLite (file-based, zero-config). Point DATABASE_URL at
PostgreSQL/MySQL for production; only the URL changes, no code changes.
"""
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from ..config import settings


class Base(DeclarativeBase):
    pass


def make_engine(url: str):
    kwargs = {}
    if url.startswith("sqlite"):
        # Allow the engine to be used from FastAPI's threadpool workers.
        kwargs["connect_args"] = {"check_same_thread": False}
    else:
        kwargs["pool_pre_ping"] = True
    return create_engine(url, **kwargs)


def make_sessionmaker(engine):
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


engine = make_engine(settings.database_url)
SessionLocal = make_sessionmaker(engine)


def init_db() -> None:
    """Create tables if missing. For real migrations use Alembic."""
    from .. import models  # noqa: F401  (register mappers on Base.metadata)
    Base.metadata.create_all(bind=engine)


