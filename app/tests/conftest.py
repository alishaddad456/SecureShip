import pytest

import app as app_module
import db

# Fake tokens built at runtime (long enough to pass the 16-char minimum, obviously not real)
READ_TOKEN = "r" * 32
WRITE_TOKEN = "w" * 32
READ = {"Authorization": f"Bearer {READ_TOKEN}"}
WRITE = {"Authorization": f"Bearer {WRITE_TOKEN}"}


@pytest.fixture
def engine():
    eng = db.make_engine("sqlite+pysqlite:///:memory:")
    db.Base.metadata.create_all(eng)
    db.set_engine(eng)
    yield eng
    db.Base.metadata.drop_all(eng)
    eng.dispose()


@pytest.fixture
def client(engine, monkeypatch):
    """App with both tokens configured and APP_ENV=test (auth enforced)."""
    monkeypatch.setenv("API_READ_TOKEN", READ_TOKEN)
    monkeypatch.setenv("API_TOKEN", WRITE_TOKEN)
    monkeypatch.setattr(app_module, "APP_ENV", "test")
    app_module.app.config.update(TESTING=True)
    return app_module.app.test_client()


@pytest.fixture
def shipment(client):
    r = client.post("/api/v1/shipments", json={"destination": "Riyadh"}, headers=WRITE)
    assert r.status_code == 201
    return r.get_json()
