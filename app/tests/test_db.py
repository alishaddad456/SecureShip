"""Database configuration, migrations, and (optionally) a real PostgreSQL test."""
import os
import uuid

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect

import db

ALEMBIC_INI = os.path.join(os.path.dirname(__file__), "..", "alembic.ini")


def test_url_from_parts_escapes_password(monkeypatch):
    for k in ("DATABASE_URL",):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("DB_HOST", "postgres")
    monkeypatch.setenv("DB_USER", "secureship")
    monkeypatch.setenv("DB_PASSWORD", "p@ss/w:rd")
    url = db.database_url()
    assert url.host == "postgres" and url.password == "p@ss/w:rd" and url.database == "secureship"


def test_missing_password_is_a_config_error(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("DB_HOST", "postgres")
    monkeypatch.setenv("DB_USER", "secureship")
    monkeypatch.delenv("DB_PASSWORD", raising=False)
    with pytest.raises(db.ConfigError):
        db.database_url()


def test_no_database_outside_local_is_a_config_error(monkeypatch):
    for k in ("DATABASE_URL", "DB_HOST"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("APP_ENV", "prod")
    with pytest.raises(db.ConfigError):
        db.database_url()


def test_local_defaults_to_sqlite(monkeypatch):
    for k in ("DATABASE_URL", "DB_HOST"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("APP_ENV", "local")
    assert str(db.database_url()).startswith("sqlite")


def _alembic(url, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", url)
    return Config(ALEMBIC_INI)


def test_migrations_upgrade_and_downgrade(tmp_path, monkeypatch):
    url = f"sqlite+pysqlite:///{tmp_path}/m.db"
    cfg = _alembic(url, monkeypatch)
    command.upgrade(cfg, "head")
    eng = db.make_engine(url)
    try:
        assert {"shipments", "shipment_events", "alembic_version"} <= set(inspect(eng).get_table_names())
        command.downgrade(cfg, "base")
        eng.dispose()  # drop cached table info before checking again
        assert set(inspect(eng).get_table_names()) == {"alembic_version"}
    finally:
        eng.dispose()


def test_wait_for_db_gives_up(monkeypatch):
    db.set_engine(db.make_engine("sqlite+pysqlite:////nonexistent-dir/x.db"))
    monkeypatch.setattr(db.time, "sleep", lambda s: None)
    with pytest.raises(SystemExit):
        db.wait_for_db(timeout=0)


@pytest.mark.skipif(not os.getenv("TEST_POSTGRES_URL"), reason="set TEST_POSTGRES_URL to run")
def test_postgres_two_replicas_share_data(monkeypatch):
    """Two engines = two pods. Data written by one is visible to the other."""
    url = os.environ["TEST_POSTGRES_URL"]
    command.upgrade(_alembic(url, monkeypatch), "head")
    pod_a, pod_b = db.make_engine(url), db.make_engine(url)
    sid = str(uuid.uuid4())
    db.set_engine(pod_a)
    with db.session() as s, s.begin():
        s.add(db.Shipment(id=sid, destination="Riyadh", status="CREATED"))
    db.set_engine(pod_b)
    with db.session() as s:
        assert s.get(db.Shipment, sid).destination == "Riyadh"
    pod_a.dispose()
    pod_b.dispose()
    command.upgrade(_alembic(url, monkeypatch), "head")  # second run is a no-op (idempotent)


def test_password_from_file(tmp_path, monkeypatch):
    secret = tmp_path / "password"
    secret.write_text("from-a-file\n")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("DB_PASSWORD", raising=False)
    monkeypatch.setenv("DB_HOST", "postgres")
    monkeypatch.setenv("DB_USER", "secureship")
    monkeypatch.setenv("DB_PASSWORD_FILE", str(secret))
    assert db.database_url().password == "from-a-file"
    monkeypatch.setenv("DB_PASSWORD_FILE", str(tmp_path / "missing"))
    with pytest.raises(db.ConfigError):
        db.database_url()
