"""SecureShip - a small shipment-tracking API used as the workload for the DevSecOps/SRE project.

Endpoints (all /api/v1 endpoints need a Bearer token):
  GET   /healthz                              liveness  - process is alive (no DB check)
  GET   /readyz                               readiness - process AND database are OK
  GET   /metrics                              Prometheus metrics (not exposed by the Ingress)
  GET   /api/v1/shipments[?status=&limit=&offset=]   list shipments        scope: read
  POST  /api/v1/shipments   {"destination": "Riyadh"}   create shipment       scope: write
  GET   /api/v1/shipments/<id>                          get one shipment      scope: read
  PATCH /api/v1/shipments/<id>/status {"status": "IN_TRANSIT", "note": "..."}  scope: write
  GET   /api/v1/shipments/<id>/events                   tracking history      scope: read

Authentication vs authorization:
  - Authentication = WHO are you?  We check the Bearer token matches a configured token.
                     Missing or wrong token -> 401 Unauthorized.
  - Authorization  = WHAT may you do?  Each token has a scope. The read token may only read;
                     the write token (API_TOKEN) may read and write. Read token on a write
                     endpoint -> 403 Forbidden.
Tokens come from the environment (Kubernetes Secret or Vault), never from code.
"""
from __future__ import annotations

import hmac
import json
import logging
import os
import re
import time
import uuid
from functools import wraps

from flask import Flask, g, jsonify, request
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from werkzeug.exceptions import HTTPException

import db
from db import Shipment, ShipmentEvent

APP_VERSION = os.getenv("APP_VERSION", "dev")
APP_ENV = os.getenv("APP_ENV", "local")
MIN_TOKEN_LENGTH = 16

# Allowed status changes. Anything else is rejected with 409 Conflict.
TRANSITIONS: dict[str, set[str]] = {
    "CREATED": {"IN_TRANSIT", "CANCELLED"},
    "IN_TRANSIT": {"OUT_FOR_DELIVERY"},
    "OUT_FOR_DELIVERY": {"DELIVERED", "FAILED_DELIVERY"},
    "FAILED_DELIVERY": {"OUT_FOR_DELIVERY", "CANCELLED"},
    "DELIVERED": set(),
    "CANCELLED": set(),
}
STATUSES = set(TRANSITIONS)
UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


# ---------------------------------------------------------------------------------------------
# Structured (JSON) logging - one JSON object per line, safe for any message content
# ---------------------------------------------------------------------------------------------
class JsonFormatter(logging.Formatter):
    EXTRA = ("request_id", "method", "path", "status", "duration_ms", "shipment_id")

    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        for key in self.EXTRA:
            if hasattr(record, key):
                entry[key] = getattr(record, key)
        if record.exc_info:
            entry["exc"] = self.formatException(record.exc_info)
        return json.dumps(entry)


_handler = logging.StreamHandler()
_handler.setFormatter(JsonFormatter())
log = logging.getLogger("secureship")
log.handlers[:] = [_handler]
log.setLevel(os.getenv("LOG_LEVEL", "INFO"))
log.propagate = False

# ---------------------------------------------------------------------------------------------
# Prometheus metrics
# ---------------------------------------------------------------------------------------------
REQUESTS = Counter("http_requests_total", "Total HTTP requests", ["method", "endpoint", "status"])
LATENCY = Histogram("http_request_duration_seconds", "Request latency", ["method", "endpoint"],
                    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5))
SHIPMENTS_CREATED = Counter("shipments_created_total", "Shipments created")
STATUS_CHANGES = Counter("shipment_status_changes_total", "Shipment status changes", ["status"])
DB_ERRORS = Counter("db_errors_total", "Database errors seen by the API")
AUTH_FAILURES = Counter("auth_failures_total", "Rejected requests", ["reason"])

app = Flask(__name__)
app.json.sort_keys = False


# ---------------------------------------------------------------------------------------------
# Request lifecycle: request id, timing, metrics, security headers, access log
# ---------------------------------------------------------------------------------------------
@app.before_request
def _start():
    g.start = time.perf_counter()
    rid = request.headers.get("X-Request-ID", "")
    g.request_id = rid if REQUEST_ID_RE.match(rid) else uuid.uuid4().hex


@app.after_request
def _finish(resp):
    endpoint = request.url_rule.rule if request.url_rule else "unknown"
    elapsed = time.perf_counter() - g.get("start", time.perf_counter())
    if endpoint != "/metrics":
        LATENCY.labels(request.method, endpoint).observe(elapsed)
        REQUESTS.labels(request.method, endpoint, resp.status_code).inc()
    resp.headers["X-Request-ID"] = g.get("request_id", "")
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Cache-Control"] = "no-store"
    quiet = endpoint in ("/healthz", "/readyz", "/metrics")
    log.log(logging.DEBUG if quiet else logging.INFO, "request", extra={
        "request_id": g.get("request_id"), "method": request.method, "path": request.path,
        "status": resp.status_code, "duration_ms": round(elapsed * 1000, 1)})
    return resp


def error(status: int, code: str, message: str):
    return jsonify(error=code, message=message, request_id=g.get("request_id")), status


@app.errorhandler(HTTPException)
def _http_error(exc: HTTPException):
    return error(exc.code or 500, (exc.name or "error").lower().replace(" ", "_"), exc.description or "")


@app.errorhandler(OperationalError)
def _db_down(exc):
    DB_ERRORS.inc()
    log.error("database unavailable: %s", exc.__class__.__name__, extra={"request_id": g.get("request_id")})
    return error(503, "database_unavailable", "The database is temporarily unavailable. Retry later.")


@app.errorhandler(SQLAlchemyError)
def _db_error(exc):
    DB_ERRORS.inc()
    log.exception("database error", extra={"request_id": g.get("request_id")})
    return error(500, "internal_error", "Unexpected database error.")


@app.errorhandler(Exception)
def _unexpected(exc):
    log.exception("unhandled error", extra={"request_id": g.get("request_id")})
    return error(500, "internal_error", "Unexpected error.")  # never leak stack traces


# ---------------------------------------------------------------------------------------------
# Authentication + authorization
# ---------------------------------------------------------------------------------------------
def _configured_tokens() -> dict[str, str]:
    """Return {token: scope}. Read per request, so a rotated Secret works after a pod restart.

    Tokens shorter than MIN_TOKEN_LENGTH are ignored: an empty or template-placeholder value
    must never become a valid password.
    """
    tokens: dict[str, str] = {}
    for env_name, scope in (("API_READ_TOKEN", "read"), ("API_TOKEN", "write")):
        value = os.getenv(env_name, "")
        if len(value) >= MIN_TOKEN_LENGTH:
            tokens[value] = scope
        elif value:
            log.warning("%s is set but shorter than %d characters - ignored", env_name, MIN_TOKEN_LENGTH)
    return tokens


def _scope_for(header: str, tokens: dict[str, str]) -> str | None:
    if not header.startswith("Bearer "):
        return None
    supplied = header[len("Bearer "):].encode()
    scope = None
    for token, token_scope in tokens.items():
        # compare against every token (constant time) so timing does not reveal which matched
        if hmac.compare_digest(supplied, token.encode()):
            scope = token_scope
    return scope


def require(needed: str):
    """Decorator: needed = 'read' or 'write'. The write token also grants read."""
    def decorator(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            tokens = _configured_tokens()
            if not tokens:
                if APP_ENV == "local":          # developer laptop only
                    return view(*args, **kwargs)
                AUTH_FAILURES.labels("not_configured").inc()
                log.error("no API token configured - refusing request (fail closed)")
                return error(401, "unauthorized", "Authentication is not configured.")
            scope = _scope_for(request.headers.get("Authorization", ""), tokens)
            if scope is None:
                AUTH_FAILURES.labels("invalid_token").inc()
                resp, status = error(401, "unauthorized", "Missing or invalid bearer token.")
                resp.headers["WWW-Authenticate"] = 'Bearer realm="secureship"'
                return resp, status
            if needed == "write" and scope != "write":
                AUTH_FAILURES.labels("insufficient_scope").inc()
                return error(403, "forbidden", "This token is read-only.")
            return view(*args, **kwargs)
        return wrapper
    return decorator


# ---------------------------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------------------------
@app.get("/healthz")
def healthz():
    # Liveness must NOT check the database: a DB outage should stop traffic (readiness),
    # not restart every pod in a loop.
    return jsonify(status="ok")


@app.get("/readyz")
def readyz():
    try:
        db.ping()
    except Exception as exc:  # noqa: BLE001
        log.warning("readiness check failed: %s", exc.__class__.__name__)
        return jsonify(status="not-ready", reason="database"), 503
    return jsonify(status="ready", version=APP_VERSION, env=APP_ENV)


@app.get("/metrics")
def metrics():
    return generate_latest(), 200, {"Content-Type": CONTENT_TYPE_LATEST}


# ---------------------------------------------------------------------------------------------
# Shipments
# ---------------------------------------------------------------------------------------------
def _json_body() -> dict:
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def _get_or_none(session, sid: str) -> Shipment | None:
    if not UUID_RE.match(sid):
        return None
    return session.get(Shipment, sid)


def _int_arg(name: str, default: int, low: int, high: int) -> int:
    try:
        value = int(request.args.get(name, default))
    except ValueError:
        value = default
    return max(low, min(high, value))


@app.get("/api/v1/shipments")
@require("read")
def list_shipments():
    limit = _int_arg("limit", 50, 1, 200)
    offset = _int_arg("offset", 0, 0, 1_000_000)
    status = request.args.get("status")
    if status and status not in STATUSES:
        return error(400, "bad_request", f"status must be one of {sorted(STATUSES)}")
    with db.session() as session:
        query = select(Shipment).order_by(Shipment.created_at.desc(), Shipment.id)
        count = select(func.count()).select_from(Shipment)
        if status:
            query, count = query.where(Shipment.status == status), count.where(Shipment.status == status)
        items = session.scalars(query.limit(limit).offset(offset)).all()
        total = session.scalar(count)
    return jsonify(items=[s.to_dict() for s in items], total=total, limit=limit, offset=offset)


@app.post("/api/v1/shipments")
@require("write")
def create_shipment():
    destination = str(_json_body().get("destination", "")).strip()
    if not destination or len(destination) > 100:
        return error(400, "bad_request", "destination is required (1-100 characters)")
    shipment = Shipment(id=str(uuid.uuid4()), destination=destination, status="CREATED")
    shipment.events.append(ShipmentEvent(status="CREATED", note="shipment created"))
    with db.session() as session, session.begin():
        session.add(shipment)
    SHIPMENTS_CREATED.inc()
    log.info("shipment created", extra={"request_id": g.request_id, "shipment_id": shipment.id})
    return jsonify(shipment.to_dict()), 201


@app.get("/api/v1/shipments/<sid>")
@require("read")
def get_shipment(sid):
    with db.session() as session:
        shipment = _get_or_none(session, sid)
        if not shipment:
            return error(404, "not_found", "shipment not found")
        return jsonify(shipment.to_dict())


@app.patch("/api/v1/shipments/<sid>/status")
@require("write")
def update_status(sid):
    body = _json_body()
    new_status = str(body.get("status", "")).strip().upper()
    note = body.get("note")
    if new_status not in STATUSES:
        return error(400, "bad_request", f"status must be one of {sorted(STATUSES)}")
    if note is not None and (not isinstance(note, str) or len(note) > 200):
        return error(400, "bad_request", "note must be a string of at most 200 characters")
    with db.session() as session, session.begin():
        # with_for_update: two pods changing the same shipment at once cannot both win
        shipment = None
        if UUID_RE.match(sid):
            shipment = session.scalar(select(Shipment).where(Shipment.id == sid).with_for_update())
        if not shipment:
            return error(404, "not_found", "shipment not found")
        if new_status not in TRANSITIONS[shipment.status]:
            return error(409, "invalid_transition",
                         f"cannot change status from {shipment.status} to {new_status}")
        shipment.status = new_status
        shipment.events.append(ShipmentEvent(status=new_status, note=note))
        session.flush()
        result = shipment.to_dict()
    STATUS_CHANGES.labels(new_status).inc()
    log.info("status changed to %s", new_status, extra={"request_id": g.request_id, "shipment_id": sid})
    return jsonify(result)


@app.get("/api/v1/shipments/<sid>/events")
@require("read")
def shipment_events(sid):
    with db.session() as session:
        shipment = _get_or_none(session, sid)
        if not shipment:
            return error(404, "not_found", "shipment not found")
        return jsonify(id=sid, status=shipment.status, events=[e.to_dict() for e in shipment.events])


if __name__ == "__main__":
    # Dev server only; containers use gunicorn via entrypoint.sh. Bind to localhost unless HOST is set.
    if APP_ENV == "local":
        db.Base.metadata.create_all(db.get_engine())
    app.run(host=os.getenv("HOST", "127.0.0.1"), port=int(os.getenv("PORT", "8080")))
