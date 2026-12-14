#!/usr/bin/env bash
# Phase 4 - run every security scanner locally (the same checks Jenkins runs).
# Usage: security/scan.sh [image]      e.g. security/scan.sh secureship:local
# Exit codes: 0 = every scan ran and passed, 1 = a scan found problems or failed to run,
#             2 = a required scanner is not installed (nothing was scanned).
set -uo pipefail
cd "$(dirname "$0")/.."
IMAGE="${1:-secureship:local}"

# A scan that did not run must never look like a scan that passed.
missing=()
for tool in gitleaks semgrep trivy checkov docker; do
  command -v "$tool" >/dev/null 2>&1 || missing+=("$tool")
done
if [ ${#missing[@]} -gt 0 ]; then
  echo "ERROR: required tools not installed: ${missing[*]}" >&2
  echo "Install them (see docs/ROADMAP.md, Phase 4) or use the Jenkins pipeline, which runs them in containers." >&2
  exit 2
fi

mkdir -p reports
fail=0
step() { echo; echo "=== $* ==="; }
failed() { echo "FAILED: $*"; fail=1; }

step "1/5 Secrets scan (gitleaks)"
gitleaks detect --source . --no-banner --report-path reports/gitleaks.json || failed "gitleaks"

step "2/5 SAST (Semgrep)"
semgrep scan --config p/python --config p/flask --config security/semgrep-rules.yml \
  --error --json --output reports/semgrep.json app/ || failed "Semgrep"

# One tool per job (no overlap): gitleaks = secrets, Semgrep = code, Trivy = dependencies
# and image, Checkov = Kubernetes/Helm/Dockerfile configuration.
step "3/5 Dependency scan (Trivy fs)"
trivy fs --scanners vuln --severity HIGH,CRITICAL --exit-code 1 \
  --skip-dirs reports --skip-dirs .venv \
  --format table . | tee reports/trivy-fs.txt || failed "Trivy fs"

step "4/5 Config scan (Checkov: Kubernetes, Helm, Dockerfile)"
checkov -d . --config-file security/.checkov.yaml -o cli -o json \
  --output-file-path reports/ || failed "Checkov"

step "5/5 Container image scan + SBOM (Trivy image)"
if docker image inspect "$IMAGE" >/dev/null 2>&1; then
  trivy image --severity HIGH,CRITICAL --ignore-unfixed --exit-code 1 "$IMAGE" \
    | tee reports/trivy-image.txt || failed "Trivy image"
  trivy image --format cyclonedx --output reports/sbom.cdx.json "$IMAGE" || failed "SBOM"
else
  failed "image $IMAGE not found - run 'make build' first (the image was NOT scanned)"
fi

echo
if [ $fail -eq 0 ]; then echo "All 5 scans ran and passed."; else echo "One or more scans FAILED or did not run - see above and reports/."; fi
exit $fail
