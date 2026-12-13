#!/bin/sh
# Container start: wait for the database, apply migrations, then start the API.
# Migrations use a PostgreSQL advisory lock, so several replicas starting together are safe.
set -eu
python /app/db.py wait "${DB_WAIT_SECONDS:-60}"
if [ "${RUN_MIGRATIONS:-true}" = "true" ]; then
  alembic -c /app/alembic.ini upgrade head
fi
# 1 worker + threads on purpose: Prometheus counters live in process memory.
# Scale with replicas (HPA), not workers. Access logs are JSON lines from the app itself.
exec gunicorn --bind "0.0.0.0:${PORT:-8080}" --workers 1 --threads 8 app:app
