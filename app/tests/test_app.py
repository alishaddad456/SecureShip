import pytest
from app import app as flask_app


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("API_TOKEN", raising=False)
    flask_app.config.update(TESTING=True)
    return flask_app.test_client()


def test_healthz(client):
    assert client.get("/healthz").status_code == 200


def test_readyz(client):
    r = client.get("/readyz")
    assert r.status_code == 200
    assert r.get_json()["status"] == "ready"


def test_create_and_get_shipment(client):
    r = client.post("/api/v1/shipments", json={"destination": "Dubai"})
    assert r.status_code == 201
    sid = r.get_json()["id"]
    r = client.get(f"/api/v1/shipments/{sid}")
    assert r.get_json()["destination"] == "Dubai"


def test_validation(client):
    assert client.post("/api/v1/shipments", json={}).status_code == 400
    assert client.post("/api/v1/shipments", json={"destination": "x" * 101}).status_code == 400


def test_not_found(client):
    assert client.get("/api/v1/shipments/nope").status_code == 404


def test_fails_closed_without_token_outside_local(client, monkeypatch):
    import app as app_module
    monkeypatch.setattr(app_module, "APP_ENV", "prod")
    assert client.post("/api/v1/shipments", json={"destination": "Jeddah"}).status_code == 401


def test_metrics(client):
    client.get("/healthz")
    body = client.get("/metrics").data.decode()
    assert "http_requests_total" in body


def test_security_headers(client):
    r = client.get("/healthz")
    assert r.headers["X-Content-Type-Options"] == "nosniff"


def test_auth_required_when_token_set(client, monkeypatch):
    monkeypatch.setenv("API_TOKEN", "s3cret")
    c = client
    assert c.post("/api/v1/shipments", json={"destination": "Jeddah"}).status_code == 401
    r = c.post("/api/v1/shipments", json={"destination": "Jeddah"},
               headers={"Authorization": "Bearer s3cret"})
    assert r.status_code == 201
