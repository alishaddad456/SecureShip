# 🚢 SecureShip – 12-Phase DevSecOps & SRE Project

A production-style platform for a small shipment-tracking API, built end-to-end to demonstrate
**DevOps, DevSecOps, GitOps, Cloud and SRE** skills for junior roles in Saudi Arabia and the UAE.

> Control machine: **Kali Linux** · Local cluster: **kind** · Cloud: **AWS EKS (me-central-1, UAE)** – only when you approve the cost.

![pipeline](https://img.shields.io/badge/CI-Jenkins-red) ![gitops](https://img.shields.io/badge/CD-Argo%20CD-orange) ![security](https://img.shields.io/badge/security-Trivy%20%7C%20Semgrep%20%7C%20Checkov-blue) ![iac](https://img.shields.io/badge/IaC-Terraform%20%7C%20Ansible-purple)

## Architecture
```mermaid
flowchart LR
  dev[Developer on Kali] -->|git push| gh[(GitHub repo)]
  gh -->|webhook| jk[Jenkins]
  subgraph CI [CI pipeline - Phase 5/6]
    jk --> t[pytest] --> s[gitleaks · Semgrep · Trivy fs · Checkov] --> b[docker build] --> ti[Trivy image + SBOM] --> p[push]
  end
  p --> reg[(Docker Hub / ECR)]
  p -->|bump tag in values-dev.yaml| gh
  gh -->|watch| argo[Argo CD]
  subgraph K8S [kind / EKS]
    argo -->|helm sync + self-heal| app[SecureShip pods]
    tr[Traefik / ALB] --> app
    vault[Vault] -->|agent injector| app
    prom[Prometheus] -->|scrape /metrics| app
    prom --> graf[Grafana] 
    prom --> am[Alertmanager] --> slack[Slack]
  end
  reg --> app
  user[User] --> tr
```
More detail: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)

## Repository layout
| Path | Phase | What it contains |
|---|---|---|
| `app/` | 0 | Flask API with health probes, Prometheus metrics, unit tests, hardened multi-stage Dockerfile |
| `scripts/validate-env.sh` | 0 | Checks every tool on the Kali control machine |
| `ansible/` | 1 | Inventory, `site.yml`, roles: `common`, `security_baseline` (SSH, UFW, fail2ban, auditd), `docker` |
| `k8s/base/` | 2 | Namespace (Pod Security `restricted`), ConfigMap, Secret, Deployment, Service |
| `k8s/advanced/` | 3 | Traefik Ingress, RBAC, NetworkPolicies, HPA + PDB, ResourceQuota/LimitRange, PVC + StatefulSet |
| `helm/secureship/` | 4 | Chart with dev/prod values, HPA, PDB, NetworkPolicy, ServiceMonitor, Vault annotations |
| `security/` | 5 | `scan.sh`, custom Semgrep rules, Checkov config, Kyverno admission policies |
| `Jenkinsfile`, `jenkins/` | 6 | Pipeline + local Jenkins (Docker Compose) |
| `gitops/argocd/` | 7 | AppProject, auto-sync dev app, manual-sync prod app |
| `monitoring/` | 8 | kube-prometheus-stack values, alert rules, Golden Signals dashboard |
| `vault/` | 9 | Vault Helm values, least-privilege policy, init/unseal/K8s-auth script |
| `terraform/eks/` | 10 | VPC, EKS (KMS, IRSA, IMDSv2, audit logs), ECR, budget alert |
| `sre/` | 11 | SLO doc, burn-rate alerts, k6 load test, chaos scripts, Velero DR drill |
| `docs/` | 12 | Roadmap, architecture, runbook, interview questions |

## Quick start (local, free)
```bash
make validate        # Phase 0 - tools present?
make test            # unit tests
make kind-up         # 3-node cluster with Calico
make k8s-advanced    # raw manifests + Traefik, metrics-server, RBAC, NetworkPolicies...
make helm-dev        # build image, load into kind, helm install into secureship-dev
echo "127.0.0.1 secureship.local dev.secureship.local" | sudo tee -a /etc/hosts
curl http://secureship.local/readyz        # Phase 2/3 manifests
curl http://dev.secureship.local/readyz    # Phase 4 Helm release
make help            # every other target
```

## Roadmap
Follow **[docs/ROADMAP.md](docs/ROADMAP.md)** – each phase has goals, exact commands, what to screenshot and a "done" checklist.

| # | Phase | Status |
|---|---|---|
| 0 | Preparation | ✅ |
| 1 | Ansible Automation | ☐ |
| 2 | Kubernetes Fundamentals | ✅ |
| 3 | Advanced Kubernetes | ✅ |
| 4 | Helm | ✅ |
| 5 | DevSecOps Security | ✅ |
| 6 | CI/CD Pipeline | ✅ |
| 7 | GitOps with Argo CD | ✅ |
| 8 | Monitoring & Observability | ✅ |
| 9 | Secrets Management | ✅ |
| 10 | AWS EKS 💰 | ☐ |
| 11 | SRE & Reliability Engineering | ✅ |
| 12 | Portfolio & Interview Preparation | ✅ |

## Security highlights
- Non-root, read-only root filesystem, all capabilities dropped, seccomp `RuntimeDefault`
- Pod Security Admission `restricted`, default-deny NetworkPolicies, least-privilege RBAC
- Pipeline blocks on leaked secrets, SAST findings, HIGH/CRITICAL CVEs and IaC misconfigurations; SBOM per build
- Secrets in Vault (Kubernetes auth, read-only policy) – never in Git
- EKS: private nodes, API restricted to your IP, KMS-encrypted Secrets, IRSA, IMDSv2, VPC flow logs, immutable ECR tags with scan-on-push

## Replace before publishing
`alishaddad1256`, `YOUR_NAME`, `ACCOUNT_ID` – search with `grep -rn YOUR_ .`

## Results (measured on kind, 3 nodes)
| Area | Result |
|---|---|
| CI/CD | Jenkins: secrets, SAST, SCA, IaC, image scan, SBOM, push, GitOps bump - all gated |
| GitOps | Argo CD auto-sync; manual drift self-healed in ~1s |
| Secrets | Vault Agent injection, Kubernetes auth, least-privilege policy, rotation without rebuild |
| Load test | 20 VUs, 114 req/s, p95 106 ms, 0.00% errors |
| Chaos | 1 replica: 24% errors (SLO broken); 2 replicas + PDB: 0.28% (SLO met) - see [RESULTS](sre/chaos/RESULTS.md) |
| DR | Cluster rebuilt from Git, RTO 42s |
| Post-mortem | [Memory-pressure incident](docs/postmortems/2026-12-05-memory-pressure.md) |

## Screenshots
| Grafana | Argo CD |
|---|---|
| ![Grafana](docs/screenshots/grafana.png) | ![Argo CD](docs/screenshots/argocd.png) |
| **Jenkins** | **Chaos test** |
| ![Jenkins](docs/screenshots/jenkins.png) | ![k6](docs/screenshots/k6-chaos.png) |
| **Pods** | **Vault** |
| ![Pods](docs/screenshots/pods.png) | ![Vault](docs/screenshots/vault.png) |
