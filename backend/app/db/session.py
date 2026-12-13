"""Database engine, session factory, and SQLite WAL configuration.

Defaults to local SQLite (`settings.sqlite_db_path`) unless `DATABASE_URL` is
configured in settings, and provides `session_scope()` for transactional work.
"""

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.db.models import Base


def get_database_url(settings: Settings | None = None) -> str:
    """Resolve SQLAlchemy URL from DATABASE_URL override or default sqlite_db_path."""
    cfg = settings or get_settings()
    if cfg.database_url.strip():
        return cfg.database_url.strip()
    cfg.sqlite_db_path.parent.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{cfg.sqlite_db_path.as_posix()}"


def build_engine(database_url: str | None = None, *, settings: Settings | None = None) -> Engine:
    """Create a SQLAlchemy 2 Engine with WAL mode enabled for SQLite."""
    url = database_url or get_database_url(settings)
    is_sqlite = url.startswith("sqlite")
    connect_args = {"check_same_thread": False, "timeout": 30} if is_sqlite else {}
    engine = create_engine(url, future=True, connect_args=connect_args)

    if is_sqlite and ":memory:" not in url:
        @event.listens_for(engine, "connect")
        def _set_sqlite_pragmas(dbapi_conn, _connection_record) -> None:
            cursor = dbapi_conn.cursor()
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return engine


def init_db(engine: Engine) -> None:
    """Create any missing tables on the target database engine."""
    Base.metadata.create_all(bind=engine)


def get_session_factory(
    database_url: str | None = None,
    *,
    settings: Settings | None = None,
) -> tuple[Engine, sessionmaker[Session]]:
    """Return an initialized (Engine, sessionmaker) pair."""
    engine = build_engine(database_url, settings=settings)
    init_db(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    return engine, factory


@contextmanager
def session_scope(
    database_url: str | None = None,
    *,
    settings: Settings | None = None,
) -> Iterator[Session]:
    """Yield a transactional SQLAlchemy Session and close engine cleanly."""
    engine, factory = get_session_factory(database_url, settings=settings)
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
        engine.dispose()
