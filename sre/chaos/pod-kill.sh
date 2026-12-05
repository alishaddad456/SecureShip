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
  # Only pick pods that are Running (skip ones already Terminating)
  pod=$(kubectl -n "$NS" get pods -l "$SELECTOR" --no-headers | awk '$3=="Running"{print "pod/"$1}' | shuf -n1)
  if [ -z "$pod" ]; then echo "[$(date +%T)] no Running pod - skipping round $i"; sleep "$INTERVAL"; continue; fi
  echo "[$(date +%T)] round $i/$ROUNDS: deleting $pod"
  kubectl -n "$NS" delete "$pod" --wait=false
  sleep "$INTERVAL"
  kubectl -n "$NS" get pods -l "$SELECTOR" --no-headers
done
echo "Done. Compare the error-rate panel during the experiment with the SLO."
