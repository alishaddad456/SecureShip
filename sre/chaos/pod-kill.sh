#!/usr/bin/env bash
# Chaos experiment: kill a random SecureShip pod every N seconds while traffic runs.
# Hypothesis: with >=2 replicas, a PDB and readiness probes, availability stays >= 99.5%.
# Run the k6 load test in another terminal and watch the Grafana SLO panel.
set -euo pipefail
NS=${NS:-secureship-dev}
INTERVAL=${INTERVAL:-30}
ROUNDS=${ROUNDS:-10}
SELECTOR=${SELECTOR:-app.kubernetes.io/name=secureship}

for i in $(seq 1 "$ROUNDS"); do
  pod=$(kubectl -n "$NS" get pods -l "$SELECTOR" -o name | shuf -n1)
  echo "[$(date +%T)] round $i/$ROUNDS: deleting $pod"
  kubectl -n "$NS" delete "$pod" --wait=false
  sleep "$INTERVAL"
  kubectl -n "$NS" get pods -l "$SELECTOR" --no-headers
done
echo "Done. Compare the error-rate panel during the experiment with the SLO."
