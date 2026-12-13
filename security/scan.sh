#!/usr/bin/env bash
# Phase 5 - run every security scanner locally (the same checks Jenkins runs).
# Usage: security/scan.sh [image]      e.g. security/scan.sh secureship:local
set -uo pipefail
cd "$(dirname "$0")/.."
IMAGE="${1:-secureship:local}"
mkdir -p reports
fail=0

step() { echo; echo "=== $* ==="; }

step "1/5 Secrets scan (gitleaks)"
if command -v gitleaks >/dev/null; then
  gitleaks detect --source . --no-banner --report-path reports/gitleaks.json || fail=1
else echo "gitleaks not installed - skipping"; fi

step "2/5 SAST (Semgrep)"
semgrep scan --config p/python --config p/flask --config security/semgrep-rules.yml \
  --error --json --output reports/semgrep.json app/ || fail=1

# One tool per job (no overlap): gitleaks = secrets, Semgrep = code, Trivy = dependencies
# and image, Checkov = Kubernetes/Helm/Dockerfile configuration.
step "3/5 Dependency scan (Trivy fs)"
trivy fs --scanners vuln --severity HIGH,CRITICAL --exit-code 1 \
  --skip-dirs reports --skip-dirs .venv \
  --format table . | tee reports/trivy-fs.txt || fail=1

step "4/5 Config scan (Checkov: Kubernetes, Helm, Dockerfile)"
checkov -d . --config-file security/.checkov.yaml -o cli -o json \
  --output-file-path reports/ || fail=1

step "5/5 Container image scan + SBOM (Trivy image)"
if docker image inspect "$IMAGE" >/dev/null 2>&1; then
  trivy image --severity HIGH,CRITICAL --ignore-unfixed --exit-code 1 "$IMAGE" \
    | tee reports/trivy-image.txt || fail=1
  trivy image --format cyclonedx --output reports/sbom.cdx.json "$IMAGE"
else echo "image $IMAGE not found - run 'make build' first"; fi

echo
[ $fail -eq 0 ] && echo "All scans passed." || echo "One or more scans FAILED - see reports/."
exit $fail
