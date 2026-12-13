import json
import logging
import uuid

import pytest

import app as app_module
import db
from conftest import READ, WRITE

API = "/api/v1/shipments"


# ---------- health ----------
def test_healthz(client):
    assert client.get("/healthz").get_json() == {"status": "ok"}


def test_readyz_checks_database(client):
    r = client.get("/readyz")
    assert r.status_code == 200 and r.get_json()["status"] == "ready"


def test_readyz_503_when_database_down(client):
    db.set_engine(db.make_engine("sqlite+pysqlite:////nonexistent-dir/x.db"))
    r = client.get("/readyz")
    assert r.status_code == 503 and r.get_json()["reason"] == "database"


def test_healthz_ok_even_when_database_down(client):
    db.set_engine(db.make_engine("sqlite+pysqlite:////nonexistent-dir/x.db"))
    assert client.get("/healthz").status_code == 200


# ---------- authentication (who are you?) ----------
@pytest.mark.parametrize("method,path", [
    ("get", API), ("post", API), ("get", f"{API}/{uuid.uuid4()}"),
    ("patch", f"{API}/{uuid.uuid4()}/status"), ("get", f"{API}/{uuid.uuid4()}/events")])
def test_every_api_endpoint_requires_a_token(client, method, path):
    r = getattr(client, method)(path, json={})
    assert r.status_code == 401
    assert r.headers["WWW-Authenticate"].startswith("Bearer")


@pytest.mark.parametrize("header", [
    "Bearer wrong-token-wrong-token", "wwwwwwwwwwwwwwwwwwwwwwwwwwwwwwww", "Basic dXNlcjpwYXNz", "Bearer "])
def test_wrong_or_malformed_token_is_rejected(client, header):
    assert client.get(API, headers={"Authorization": header}).status_code == 401


def test_fails_closed_when_no_token_configured(engine, monkeypatch):
    monkeypatch.delenv("API_TOKEN", raising=False)
    monkeypatch.delenv("API_READ_TOKEN", raising=False)
    monkeypatch.setattr(app_module, "APP_ENV", "prod")
    c = app_module.app.test_client()
    assert c.get(API).status_code == 401
    assert c.post(API, json={"destination": "Jeddah"}).status_code == 401


def test_short_token_is_ignored_so_auth_fails_closed(engine, monkeypatch):
    monkeypatch.setenv("API_TOKEN", "short")
    monkeypatch.delenv("API_READ_TOKEN", raising=False)
    monkeypatch.setattr(app_module, "APP_ENV", "prod")
    c = app_module.app.test_client()
    assert c.get(API, headers={"Authorization": "Bearer short"}).status_code == 401


def test_local_dev_without_tokens_is_open(engine, monkeypatch):
    monkeypatch.delenv("API_TOKEN", raising=False)
    monkeypatch.delenv("API_READ_TOKEN", raising=False)
    monkeypatch.setattr(app_module, "APP_ENV", "local")
    assert app_module.app.test_client().get(API).status_code == 200


# ---------- authorization (what may you do?) ----------
def test_read_token_can_read(client, shipment):
    assert client.get(API, headers=READ).status_code == 200
    assert client.get(f"{API}/{shipment['id']}", headers=READ).status_code == 200
    assert client.get(f"{API}/{shipment['id']}/events", headers=READ).status_code == 200


def test_read_token_cannot_write(client, shipment):
    assert client.post(API, json={"destination": "Dubai"}, headers=READ).status_code == 403
    r = client.patch(f"{API}/{shipment['id']}/status", json={"status": "IN_TRANSIT"}, headers=READ)
    assert r.status_code == 403 and r.get_json()["error"] == "forbidden"


def test_write_token_can_read_and_write(client, shipment):
    assert client.get(f"{API}/{shipment['id']}", headers=WRITE).status_code == 200


# ---------- CRUD + validation ----------
def test_create_and_get_shipment(client):
    r = client.post(API, json={"destination": "Dubai"}, headers=WRITE)
    assert r.status_code == 201
    body = r.get_json()
    assert body["status"] == "CREATED" and body["destination"] == "Dubai"
    assert client.get(f"{API}/{body['id']}", headers=READ).get_json()["destination"] == "Dubai"


@pytest.mark.parametrize("payload", [{}, {"destination": ""}, {"destination": "   "}, {"destination": "x" * 101}])
def test_validation(client, payload):
    r = client.post(API, json=payload, headers=WRITE)
    assert r.status_code == 400 and r.get_json()["error"] == "bad_request"


def test_non_json_body_is_rejected(client):
    r = client.post(API, data="not json", headers={**WRITE, "Content-Type": "text/plain"})
    assert r.status_code == 400


def test_list_pagination_and_filter(client):
    for city in ("Riyadh", "Jeddah", "Dammam"):
        client.post(API, json={"destination": city}, headers=WRITE)
    page = client.get(f"{API}?limit=2", headers=READ).get_json()
    assert page["total"] == 3 and len(page["items"]) == 2
    assert client.get(f"{API}?status=CREATED", headers=READ).get_json()["total"] == 3
    assert client.get(f"{API}?status=DELIVERED", headers=READ).get_json()["total"] == 0
    assert client.get(f"{API}?status=NOPE", headers=READ).status_code == 400
    assert client.get(f"{API}?limit=abc", headers=READ).status_code == 200  # falls back to default


@pytest.mark.parametrize("sid", ["nope", str(uuid.uuid4())])
def test_not_found(client, sid):
    assert client.get(f"{API}/{sid}", headers=READ).status_code == 404
    assert client.get(f"{API}/{sid}/events", headers=READ).status_code == 404
    assert client.patch(f"{API}/{sid}/status", json={"status": "IN_TRANSIT"}, headers=WRITE).status_code == 404


# ---------- status updates + tracking history ----------
def test_full_delivery_flow_records_history(client, shipment):
    url = f"{API}/{shipment['id']}/status"
    for status in ("IN_TRANSIT", "OUT_FOR_DELIVERY", "FAILED_DELIVERY", "OUT_FOR_DELIVERY", "DELIVERED"):
        r = client.patch(url, json={"status": status, "note": f"now {status}"}, headers=WRITE)
        assert r.status_code == 200 and r.get_json()["status"] == status
    events = client.get(f"{API}/{shipment['id']}/events", headers=READ).get_json()["events"]
    assert [e["status"] for e in events] == [
        "CREATED", "IN_TRANSIT", "OUT_FOR_DELIVERY", "FAILED_DELIVERY", "OUT_FOR_DELIVERY", "DELIVERED"]


def test_invalid_transition_is_409(client, shipment):
    r = client.patch(f"{API}/{shipment['id']}/status", json={"status": "DELIVERED"}, headers=WRITE)
    assert r.status_code == 409 and r.get_json()["error"] == "invalid_transition"


def test_terminal_state_cannot_change(client, shipment):
    url = f"{API}/{shipment['id']}/status"
    assert client.patch(url, json={"status": "CANCELLED"}, headers=WRITE).status_code == 200
    assert client.patch(url, json={"status": "IN_TRANSIT"}, headers=WRITE).status_code == 409


@pytest.mark.parametrize("payload", [{"status": "LOST"}, {}, {"status": "IN_TRANSIT", "note": "x" * 201},
                                     {"status": "IN_TRANSIT", "note": 123}])
def test_status_validation(client, shipment, payload):
    assert client.patch(f"{API}/{shipment['id']}/status", json=payload, headers=WRITE).status_code == 400


def test_status_is_case_insensitive(client, shipment):
    r = client.patch(f"{API}/{shipment['id']}/status", json={"status": "in_transit"}, headers=WRITE)
    assert r.status_code == 200 and r.get_json()["status"] == "IN_TRANSIT"


# ---------- errors, headers, observability ----------
def test_database_down_returns_503_json(client):
    db.set_engine(db.make_engine("sqlite+pysqlite:////nonexistent-dir/x.db"))
    r = client.get(API, headers=READ)
    assert r.status_code == 503 and r.get_json()["error"] == "database_unavailable"


def test_unknown_route_and_method_return_json(client):
    assert client.get("/nope").get_json()["error"] == "not_found"
    assert client.delete(API, headers=WRITE).status_code == 405


def test_request_id_is_echoed_or_generated(client):
    assert client.get("/healthz", headers={"X-Request-ID": "abc-123"}).headers["X-Request-ID"] == "abc-123"
    generated = client.get("/healthz", headers={"X-Request-ID": "bad id with spaces"}).headers["X-Request-ID"]
    assert generated and " " not in generated


def test_security_headers(client):
    r = client.get("/healthz")
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["X-Frame-Options"] == "DENY"
    assert r.headers["Cache-Control"] == "no-store"


def test_metrics(client, shipment):
    body = client.get("/metrics").data.decode()
    for name in ("http_requests_total", "shipments_created_total", "auth_failures_total"):
        assert name in body


def test_json_logs_are_valid_json_even_with_quotes():
    record = logging.LogRecord("secureship", logging.INFO, __file__, 1, 'say "hi"', None, None)
    record.request_id = "r1"
    entry = json.loads(app_module.JsonFormatter().format(record))
    assert entry["msg"] == 'say "hi"' and entry["request_id"] == "r1"
