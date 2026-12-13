#!/usr/bin/env bash
# Run a CI tool container that gets a COPY of the workspace only.
#
# Why: the old pipeline used `--volumes-from jenkins`, which mounted the whole Jenkins home
# (credentials.xml, secrets/master.key, ...) into third-party tool images. A compromised
# image could have stolen every credential. Now each tool sees only the source code.
#
# Usage:  ci/run-isolated.sh <name> [docker options...] <image> [args...]
#         COPY_OUT="app/report.xml sbom.cdx.json" ci/run-isolated.sh ...   # files to copy back
set -euo pipefail
name="ci-${BUILD_TAG:-local}-$1"
name=$(printf '%s' "$name" | tr -c 'a-zA-Z0-9_.-' '-')
shift
cleanup() { docker rm -f "$name" >/dev/null 2>&1 || true; }
trap cleanup EXIT

docker create --name "$name" -w /src "$@" >/dev/null   # -w given later in "$@" overrides /src
docker cp "${WORKSPACE:-$PWD}/." "$name:/src"
rc=0
docker start -a "$name" || rc=$?
for f in ${COPY_OUT:-}; do
  docker cp "$name:/src/$f" "${WORKSPACE:-$PWD}/$f" 2>/dev/null || echo "note: $f was not produced"
done
exit "$rc"
