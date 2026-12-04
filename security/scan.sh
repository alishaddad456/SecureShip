#!/usr/bin/env bash
# Phase 5 - run every security scanner locally (the same checks Jenkins runs).
# Usage: security/scan.sh [image]      e.g. security/scan.sh secureship:local
set -uo pipefail
cd "$(dirname "$0")/.."
IMAGE="${1:-secureship:local}"
mkdir -p reports
fail=0

step() { echo; echo "=== $* ==="; }

step "1/6 Secrets scan (gitleaks)"
if command -v gitleaks >/dev/null; then
  gitleaks detect --source . --no-banner --report-path reports/gitleaks.json || fail=1
else echo "gitleaks not installed - skipping"; fi

step "2/6 SAST (Semgrep)"
semgrep scan --config p/python --config p/flask --config security/semgrep-rules.yml \
  --error --json --output reports/semgrep.json app/ || fail=1

step "3/6 Dependency scan (pip-audit + Trivy fs)"
pip-audit -r app/requirements.txt -f json -o reports/pip-audit.json || fail=1
trivy fs --scanners vuln,secret,misconfig --severity HIGH,CRITICAL --exit-code 1 \
  --tf-exclude-downloaded-modules --skip-dirs reports --skip-dirs .venv \
  --format table . | tee reports/trivy-fs.txt || fail=1

step "4/6 IaC scan (Checkov: Terraform, Kubernetes, Helm, Dockerfile)"
checkov -d . --config-file security/.checkov.yaml -o cli -o json \
  --output-file-path reports/ || fail=1

step "5/6 Container image scan (Trivy image)"
if docker image inspect "$IMAGE" >/dev/null 2>&1; then
  trivy image --severity HIGH,CRITICAL --ignore-unfixed --exit-code 1 "$IMAGE" \
    | tee reports/trivy-image.txt || fail=1
  trivy image --format cyclonedx --output reports/sbom.cdx.json "$IMAGE"
else echo "image $IMAGE not found - run 'make build' first"; fi

step "6/6 Kubernetes cluster scan (Trivy k8s) - only if a cluster is reachable"
if kubectl cluster-info >/dev/null 2>&1; then
  trivy k8s --include-namespaces secureship --report summary | tee reports/trivy-k8s.txt
else echo "no cluster - skipping"; fi

echo
[ $fail -eq 0 ] && echo "All scans passed." || echo "One or more scans FAILED - see reports/."
exit $fail
