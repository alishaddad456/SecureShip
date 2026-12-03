#!/usr/bin/env bash
# Chaos experiment: drain one worker node (simulates node maintenance / failure).
# The PDB must prevent all replicas being evicted at once.
set -euo pipefail
NODE=${1:-$(kubectl get nodes -l '!node-role.kubernetes.io/control-plane' -o name | head -n1 | cut -d/ -f2)}
echo "Draining $NODE ..."
kubectl drain "$NODE" --ignore-daemonsets --delete-emptydir-data --timeout=180s
kubectl get pods -A -o wide | grep secureship || true
read -rp "Press Enter to uncordon $NODE"
kubectl uncordon "$NODE"
