"""
Database engine, session management, and SQLite pragmas.

This module creates the SQLAlchemy engine with the required SQLite settings:
- PRAGMA foreign_keys=ON (enforce foreign key constraints)
- PRAGMA journal_mode=WAL (write-ahead logging for better concurrency)
- PRAGMA busy_timeout=5000 (wait up to 5s for locked database)

It also provides a sessionmaker and a FastAPI dependency (get_db) for
request-scoped database sessions.
"""

from contextlib import contextmanager
from typing import Generator

from sqlalchemy import create_engine, event, Engine
from sqlalchemy.orm import sessionmaker, Session, DeclarativeBase

from app.config import settings


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy models."""
    pass


# Create engine with SQLite-specific configuration
engine = create_engine(
    settings.DATABASE_URL,
    connect_args={"check_same_thread": False},  # Required for SQLite with FastAPI
    pool_pre_ping=True,  # Verify connections before use
)


@event.listens_for(engine, "connect")
def set_sqlite_pragmas(dbapi_connection, connection_record) -> None:
    """Apply required SQLite pragmas on every new connection."""
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA busy_timeout=5000")
    cursor.close()


# Session factory for request-scoped sessions
SessionLocal = sessionmaker(
    bind=engine,
    autocommit=False,
    autoflush=False,
    expire_on_commit=False,
    class_=Session,
)


def get_db() -> Generator[Session, None, None]:
    """
    FastAPI dependency that provides a database session per request.

    Usage:
        @app.get("/items")
        def read_items(db: Session = Depends(get_db)):
            ...

    The session is automatically closed after the request.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def get_db_context() -> Generator[Session, None, None]:
    """
    Context manager for database sessions outside of FastAPI requests.

    Usage:
        with get_db_context() as db:
            db.query(...)

    Commits on success, rolls back on exception, always closes.
    """
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def init_db() -> None:
    """Create all tables. Called at startup (or by Alembic)."""
    Base.metadata.create_all(bind=engine)
