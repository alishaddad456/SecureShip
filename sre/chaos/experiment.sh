#!/usr/bin/env bash
# Load test + pod-kill at the same time.  Usage: bash sre/chaos/experiment.sh A|B
set -euo pipefail
cd "$(dirname "$0")/../.."
case "${1:-}" in
  A) NS=secureship; SEL=app=secureship; URL=http://secureship.local; VUS=2
     TOKEN=$(kubectl -n secureship get secret secureship-secret -o jsonpath='{.data.API_TOKEN}' | base64 -d) ;;
  B) NS=secureship-dev; SEL=app.kubernetes.io/name=secureship; URL=http://dev.secureship.local; VUS=20
     ROOT=$(python3 -c 'import json;print(json.load(open("vault/vault-init.json"))["root_token"])')
     TOKEN=$(kubectl -n vault exec vault-0 -- env VAULT_TOKEN="$ROOT" vault kv get -field=API_TOKEN secret/secureship/app) ;;
  *) echo "usage: $0 A|B"; exit 1 ;;
esac
[ -n "$TOKEN" ] || { echo "ERROR: token is empty"; exit 1; }
echo "token ok (${#TOKEN} chars) - test $1: $URL, $VUS VUs, pod-kill in $NS"
(sleep 15; NS=$NS SELECTOR=$SEL ROUNDS=4 INTERVAL=20 bash sre/chaos/pod-kill.sh) > "/tmp/chaos-$1.log" 2>&1 &
docker run --rm -i --network host -e BASE_URL="$URL" -e API_TOKEN="$TOKEN" \
  grafana/k6 run --quiet --vus "$VUS" --duration 2m - < sre/k6/load-test.js || true
wait
cat "/tmp/chaos-$1.log"
