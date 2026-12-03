#!/usr/bin/env bash
# Phase 0 - validate the Kali Linux control machine has every tool the project needs.
set -uo pipefail

GREEN='\033[0;32m'; RED='\033[0;31m'; NC='\033[0m'
missing=0

check() {
  local name=$1 cmd=$2 hint=$3
  if out=$(eval "$cmd" 2>/dev/null | head -n1); then
    printf "${GREEN}[OK]${NC}   %-10s %s\n" "$name" "$out"
  else
    printf "${RED}[MISS]${NC} %-10s install: %s\n" "$name" "$hint"
    missing=$((missing+1))
  fi
}

echo "== SecureShip environment check =="
check git       "git --version"                       "sudo apt install -y git"
check docker    "docker --version"                    "sudo apt install -y docker.io && sudo usermod -aG docker \$USER"
check kind      "kind version"                        "go install sigs.k8s.io/kind@latest  (or download the binary from kind.sigs.k8s.io)"
check kubectl   "kubectl version --client"            "sudo apt install -y kubernetes-client  (or the binary from dl.k8s.io)"
check helm      "helm version --short"                "curl -fsSL https://raw.githubusercontent.com/helm/helm/main/scripts/get-helm-3 | bash"
check terraform "terraform version"                   "HashiCorp apt repo: developer.hashicorp.com/terraform/install"
check ansible   "ansible --version"                   "sudo apt install -y ansible"
check python3   "python3 --version"                   "sudo apt install -y python3 python3-pip python3-venv"
check trivy     "trivy --version"                     "sudo apt install -y trivy"
check semgrep   "semgrep --version"                   "pipx install semgrep"
check checkov   "checkov --version"                   "pipx install checkov"
check aws       "aws --version"                       "sudo apt install -y awscli  (only needed for Phase 10)"
check k6        "k6 version"                          "sudo apt install -y k6  (grafana apt repo; Phase 11)"
check argocd    "argocd version --client --short"     "github.com/argoproj/argo-cd/releases (optional CLI)"
check vault     "vault version"                       "HashiCorp apt repo (optional CLI)"

echo
if docker info >/dev/null 2>&1; then
  echo -e "${GREEN}[OK]${NC}   docker daemon reachable"
else
  echo -e "${RED}[MISS]${NC} docker daemon not reachable: sudo systemctl enable --now docker; re-login after usermod"
  missing=$((missing+1))
fi

echo
[ "$missing" -eq 0 ] && echo "All tools present - ready for Phase 1." || echo "$missing item(s) missing."
exit "$missing"
