"""SecureShip - a small shipment-tracking API used as the workload for the DevSecOps/SRE project.

Endpoints:
  GET  /healthz            liveness probe
  GET  /readyz             readiness probe
  GET  /api/v1/shipments   list shipments
  POST /api/v1/shipments   create shipment  {"destination": "Riyadh"}
  GET  /api/v1/shipments/<id>
  GET  /metrics            Prometheus metrics
"""
import hmac
import os
import time
import uuid
import logging

from flask import Flask, jsonify, request, g
from prometheus_client import Counter, Histogram, generate_latest, CONTENT_TYPE_LATEST

APP_VERSION = os.getenv("APP_VERSION", "dev")
APP_ENV = os.getenv("APP_ENV", "local")

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"),
                    format='{"ts":"%(asctime)s","level":"%(levelname)s","msg":"%(message)s"}')
log = logging.getLogger("secureship")

REQUESTS = Counter("http_requests_total", "Total HTTP requests",
                   ["method", "endpoint", "status"])
LATENCY = Histogram("http_request_duration_seconds", "Request latency",
                    ["method", "endpoint"],
                    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5))
SHIPMENTS_CREATED = Counter("shipments_created_total", "Shipments created")

app = Flask(__name__)
SHIPMENTS: dict[str, dict] = {}
READY = {"value": True}


@app.before_request
def _start_timer():
    g.start = time.perf_counter()


@app.after_request
def _record(resp):
    endpoint = request.url_rule.rule if request.url_rule else "unknown"
    if endpoint != "/metrics":
        LATENCY.labels(request.method, endpoint).observe(time.perf_counter() - g.start)
        REQUESTS.labels(request.method, endpoint, resp.status_code).inc()
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    return resp


def _authorized() -> bool:
    # Token comes from a Kubernetes Secret or Vault - never hard-coded. Read per request.
    token = os.getenv("API_TOKEN", "")
    if not token:
        # Fail closed: a missing secret must not silently disable auth.
        # Only a local dev run (APP_ENV=local, the default) may skip auth.
        return APP_ENV == "local"
    supplied = request.headers.get("Authorization", "")
    return hmac.compare_digest(supplied, f"Bearer {token}")


@app.get("/healthz")
def healthz():
    return jsonify(status="ok")


@app.get("/readyz")
def readyz():
    if not READY["value"]:
        return jsonify(status="not-ready"), 503
    return jsonify(status="ready", version=APP_VERSION, env=APP_ENV)


@app.get("/api/v1/shipments")
def list_shipments():
    return jsonify(list(SHIPMENTS.values()))


@app.post("/api/v1/shipments")
def create_shipment():
    if not _authorized():
        return jsonify(error="unauthorized"), 401
    data = request.get_json(silent=True) or {}
    destination = str(data.get("destination", "")).strip()
    if not destination or len(destination) > 100:
        return jsonify(error="destination is required (max 100 chars)"), 400
    sid = str(uuid.uuid4())
    SHIPMENTS[sid] = {"id": sid, "destination": destination, "status": "CREATED"}
    SHIPMENTS_CREATED.inc()
    log.info("shipment created id=%s", sid)
    return jsonify(SHIPMENTS[sid]), 201


@app.get("/api/v1/shipments/<sid>")
def get_shipment(sid):
    item = SHIPMENTS.get(sid)
    if not item:
        return jsonify(error="not found"), 404
    return jsonify(item)


@app.get("/metrics")
def metrics():
    return generate_latest(), 200, {"Content-Type": CONTENT_TYPE_LATEST}


if __name__ == "__main__":
    # Dev server only; containers use gunicorn. Bind to localhost unless HOST is set.
    app.run(host=os.getenv("HOST", "127.0.0.1"), port=int(os.getenv("PORT", "8080")))
