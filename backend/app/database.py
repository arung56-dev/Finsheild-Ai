import logging
from pathlib import Path

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import declarative_base, sessionmaker

from app.config import get_settings

logger = logging.getLogger(__name__)

settings = get_settings()

is_sqlite = settings.database_url.startswith("sqlite")
connect_args = {"check_same_thread": False, "timeout": 30} if is_sqlite else {}
engine_kwargs = {
    "connect_args": connect_args,
    "pool_pre_ping": True,
}
if not is_sqlite:
    engine_kwargs.update({"pool_size": 10, "max_overflow": 20})

engine = create_engine(settings.database_url, **engine_kwargs)

if is_sqlite:

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA busy_timeout=10000")
        cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def check_database_connection() -> tuple[bool, str]:
    """Execute a lightweight query to confirm active database connectivity."""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True, engine.dialect.name
    except (SQLAlchemyError, OSError) as exc:
        logger.warning("Database health check failed: %s", exc)
        return False, str(exc)


def get_alembic_revision_status() -> dict[str, str | bool | None]:
    """Compare DB alembic_version against Alembic head revision."""
    try:
        from alembic.config import Config
        from alembic.script import ScriptDirectory

        ini_path = Path(__file__).resolve().parents[1] / "alembic.ini"
        alembic_cfg = Config(str(ini_path))
        script = ScriptDirectory.from_config(alembic_cfg)
        head_rev = script.get_current_head()
    except (OSError, ValueError, KeyError) as exc:
        logger.warning("Unable to resolve Alembic head revision: %s", exc)
        head_rev = None

    current_rev = None
    try:
        inspector = inspect(engine)
        if inspector.has_table("alembic_version"):
            with engine.connect() as conn:
                current_rev = conn.execute(text("SELECT version_num FROM alembic_version LIMIT 1")).scalar()
    except (SQLAlchemyError, OSError) as exc:
        logger.warning("Unable to inspect current Alembic revision: %s", exc)
        current_rev = None

    return {
        "current_revision": current_rev,
        "head_revision": head_rev,
        "is_at_head": bool(current_rev and head_rev and current_rev == head_rev),
    }


def ensure_tables_initialized() -> None:
    """
    Alembic is the authoritative schema mechanism.
    In non-development mode, refuse implicit create_all and verify migrations are applied.
    In development mode, allow create_all fallback only if the DB has not been migrated yet.
    """
    import app.models  # noqa: F401

    inspector = inspect(engine)
    if settings.environment.strip().lower() != "development":
        if not inspector.has_table("accounts") or not inspector.has_table("alembic_version"):
            raise RuntimeError(
                "Database schema is not migrated. Run `alembic upgrade head` before starting in non-development mode."
            )
        rev_status = get_alembic_revision_status()
        if rev_status["head_revision"] and not rev_status["is_at_head"]:
            raise RuntimeError(
                f"Database revision {rev_status['current_revision']} is behind head {rev_status['head_revision']}. Run `alembic upgrade head`."
            )
        return

    if (
        not inspector.has_table("accounts")
        or not inspector.has_table("roles")
        or not inspector.has_table("token_blacklist")
    ):
        Base.metadata.create_all(bind=engine, checkfirst=True)
