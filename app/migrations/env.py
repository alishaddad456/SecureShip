"""Alembic environment: uses the same connection settings as the app (db.database_url)."""
import sys
from logging.config import fileConfig
from pathlib import Path

from alembic import context
from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # make `import db` work
import db  # noqa: E402

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = db.Base.metadata
LOCK_ID = 7_404_000_001  # any constant: all replicas must use the same one


def run_migrations_online() -> None:
    engine = db.make_engine()
    try:
        with engine.connect() as connection:
            postgres = connection.dialect.name == "postgresql"
            if postgres:
                # Several pods may start at the same time. A session-level advisory lock makes
                # them run migrations one after another instead of racing.
                connection.execute(text("SELECT pg_advisory_lock(:id)"), {"id": LOCK_ID})
                connection.commit()
            try:
                context.configure(connection=connection, target_metadata=target_metadata)
                with context.begin_transaction():
                    context.run_migrations()
                connection.commit()
            finally:
                if postgres:
                    connection.execute(text("SELECT pg_advisory_unlock(:id)"), {"id": LOCK_ID})
                    connection.commit()
    finally:
        engine.dispose()  # close pooled connections; the app opens its own engine afterwards

if context.is_offline_mode():
    raise SystemExit("Offline mode is not used in this project")
run_migrations_online()
