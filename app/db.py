"""Database layer for SecureShip: connection settings, models and sessions.

Why a database: the first version kept shipments in a Python dict. Every pod had its own
copy, so a restart lost all data and a shipment created on pod A was "not found" on pod B.
Now every replica talks to the same PostgreSQL database.

Connection settings (first match wins):
  1. DATABASE_URL                       e.g. postgresql+psycopg://user:pass@host:5432/db
  2. DB_HOST + DB_USER + DB_PASSWORD_FILE (or DB_PASSWORD) (+ DB_PORT, DB_NAME, DB_SSLMODE)
                                        - used by Kubernetes: the password is a Secret mounted as a
                                        file (not an env var), the rest comes from a ConfigMap
  3. APP_ENV=local only: a SQLite file in /tmp, so `python app.py` works without a database
"""
from __future__ import annotations

import os
import sys
import time
from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, Integer, String, create_engine, text
from sqlalchemy.engine import URL, Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker
from sqlalchemy.pool import StaticPool


class ConfigError(RuntimeError):
    """Raised when no database is configured outside local development."""


def database_url() -> str | URL:
    if os.getenv("DATABASE_URL"):
        return os.environ["DATABASE_URL"]
    if os.getenv("DB_HOST"):
        password = _db_password()
        missing = [k for k, v in (("DB_USER", os.getenv("DB_USER")), ("DB_PASSWORD", password)) if not v]
        if missing:
            raise ConfigError(f"DB_HOST is set but {', '.join(missing)} is missing")
        # URL.create escapes special characters in the password safely
        return URL.create(
            "postgresql+psycopg",
            username=os.environ["DB_USER"],
            password=password,
            host=os.environ["DB_HOST"],
            port=int(os.getenv("DB_PORT", "5432")),
            database=os.getenv("DB_NAME", "secureship"),
            query={"sslmode": os.getenv("DB_SSLMODE", "prefer")},
        )
    if os.getenv("APP_ENV", "local") == "local":
        return "sqlite+pysqlite:////tmp/secureship.db"
    raise ConfigError("No database configured: set DATABASE_URL or DB_HOST/DB_USER/DB_PASSWORD")


def _db_password() -> str:
    path = os.getenv("DB_PASSWORD_FILE")
    if path:
        try:
            with open(path, encoding="utf-8") as fh:
                return fh.read().strip()
        except OSError as exc:
            raise ConfigError(f"cannot read DB_PASSWORD_FILE: {exc.strerror}") from None
    return os.getenv("DB_PASSWORD", "")


def make_engine(url: str | URL | None = None) -> Engine:
    url = url or database_url()
    if str(url).startswith("sqlite") and ":memory:" in str(url):
        # one shared in-memory database for all threads (tests)
        return create_engine(url, connect_args={"check_same_thread": False}, poolclass=StaticPool)
    if str(url).startswith("sqlite"):
        return create_engine(url, connect_args={"check_same_thread": False})
    return create_engine(
        url,
        pool_pre_ping=True,          # drop dead connections (e.g. after a DB restart) before use
        pool_size=5, max_overflow=5,  # 1 gunicorn worker x 8 threads
        pool_recycle=1800,
        connect_args={"connect_timeout": 3},
    )


_engine: Engine | None = None
SessionLocal = sessionmaker(expire_on_commit=False)


def get_engine() -> Engine:
    """Create the engine on first use, so importing the app never opens a connection."""
    global _engine
    if _engine is None:
        _engine = make_engine()
        SessionLocal.configure(bind=_engine)
    return _engine


def set_engine(engine: Engine) -> None:
    """Used by tests to point the app at a throwaway database."""
    global _engine
    _engine = engine
    SessionLocal.configure(bind=engine)


def session():
    """New ORM session bound to the shared engine (creates the engine on first use)."""
    get_engine()
    return SessionLocal()


def ping() -> None:
    with get_engine().connect() as conn:
        conn.execute(text("SELECT 1"))


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Shipment(Base):
    __tablename__ = "shipments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    destination: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow,
                                                 onupdate=utcnow, nullable=False)
    events: Mapped[list["ShipmentEvent"]] = relationship(
        back_populates="shipment", order_by="ShipmentEvent.id", cascade="all, delete-orphan")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "destination": self.destination,
            "status": self.status,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }


class ShipmentEvent(Base):
    """Tracking history: one row per status change."""
    __tablename__ = "shipment_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    shipment_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("shipments.id", ondelete="CASCADE"), index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    note: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    shipment: Mapped[Shipment] = relationship(back_populates="events")

    def to_dict(self) -> dict:
        return {"status": self.status, "note": self.note, "at": self.created_at.isoformat()}


def wait_for_db(timeout: int = 60) -> None:
    """Block until the database accepts connections (used by the container entrypoint)."""
    deadline = time.monotonic() + timeout
    while True:
        try:
            ping()
            return
        except ConfigError:
            raise
        except Exception as exc:  # noqa: BLE001 - any connection error means "not yet"
            if time.monotonic() > deadline:
                raise SystemExit(f"database not reachable after {timeout}s: {exc.__class__.__name__}")
            print(f"waiting for database ({exc.__class__.__name__})...", file=sys.stderr, flush=True)
            time.sleep(2)


if __name__ == "__main__":
    # python db.py wait [seconds]
    if len(sys.argv) >= 2 and sys.argv[1] == "wait":
        wait_for_db(int(sys.argv[2]) if len(sys.argv) > 2 else 60)
        print("database is reachable")
    else:
        raise SystemExit("usage: python db.py wait [seconds]")
