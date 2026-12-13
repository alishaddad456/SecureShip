# ---- build stage -------------------------------------------------------------
FROM python:3.12-slim AS build
WORKDIR /build
COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

# ---- runtime stage -----------------------------------------------------------
# NOTE: 1 gunicorn worker + threads on purpose: Prometheus counters live in process
# memory. Data lives in PostgreSQL. Scale with replicas (HPA), not workers.
FROM python:3.12-slim
ARG APP_VERSION=dev
LABEL org.opencontainers.image.title="secureship" \
      org.opencontainers.image.source="https://github.com/alishaddad456/secureship" \
      org.opencontainers.image.version="${APP_VERSION}"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    APP_VERSION=${APP_VERSION} \
    PORT=8080

# Patch OS packages, create an unprivileged user with a fixed UID (matches runAsUser in k8s)
RUN apt-get update && apt-get upgrade -y && rm -rf /var/lib/apt/lists/* \
 && groupadd --gid 10001 app && useradd --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app

COPY --from=build /install /usr/local
WORKDIR /app
# Code is owned by root and read-only for the app user (it only needs to read it)
COPY app.py db.py alembic.ini entrypoint.sh ./
COPY migrations ./migrations
RUN chmod 0755 /app/entrypoint.sh

USER 10001
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8080/healthz').status==200 else 1)"
CMD ["/app/entrypoint.sh"]
