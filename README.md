# 🚢 SecureShip – Kubernetes DevSecOps & SRE Platform

A production-style delivery platform for a small shipment-tracking API, built and operated end-to-end
on a local Kubernetes cluster: secure CI/CD, GitOps, Kubernetes hardening, secrets management,
observability and SRE practices. **No cloud account needed** – everything runs on one laptop.

> Control machine: **Kali Linux** · Cluster: **kind** (3 nodes, Calico) · Data: **PostgreSQL**

![pipeline](https://img.shields.io/badge/CI-Jenkins-red) ![gitops](https://img.shields.io/badge/CD-Argo%20CD-orange) ![security](https://img.shields.io/badge/security-gitleaks%20%7C%20Semgrep%20%7C%20Trivy%20%7C%20Checkov-blue) ![k8s](https://img.shields.io/badge/runtime-Kubernetes%20%7C%20Helm-326ce5)

## The problem
Small teams often ship containers with no security checks, keep secrets in plain Kubernetes Secrets or CI variables,
deploy by hand (so the cluster drifts from Git), and only learn about outages from users.
SecureShip shows one way to fix that on a single API:
- **Every build is gated:** secrets, code, dependencies, configuration and the image are scanned before anything is pushed.
- **Git is the only way to deploy:** Argo CD syncs the cluster and reverts manual changes.
- **Secrets live in Vault**, injected at runtime with least-privilege access.
- **Reliability is measured, not assumed:** SLOs, burn-rate alerts, load tests and chaos experiments.

## Architecture
```mermaid
flowchart LR
  dev[Developer on Kali] -->|git push| gh[(GitHub repo)]
  gh -->|SCM poll| jk[Jenkins]
  subgraph CI [CI pipeline]
    jk --> t[pytest] --> s[gitleaks · Semgrep · Trivy fs · Checkov] --> b[docker build] --> ti[Trivy image + SBOM] --> p[push]
  end
  p --> reg[(Docker Hub)]
  p -->|bump tag in values-dev.yaml| gh
  gh -->|watch| argo[Argo CD]
  subgraph K8S [kind cluster]
    argo -->|helm sync + self-heal| app[SecureShip pods]
    tr[Traefik] --> app
    app --> db[(PostgreSQL)]
    vault[Vault] -->|agent injector| app
    prom[Prometheus] -->|scrape /metrics| app
    prom --> graf[Grafana]
    prom --> am[Alertmanager] --> slack[Slack]
  end
  reg --> app
  user[User] --> tr
  jk -.->|verify /readyz version| tr
```
More detail: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)

## The API
| Method | Path | Token scope |
|---|---|---|
| GET | `/api/v1/shipments?status=&limit=&offset=` | read |
| POST | `/api/v1/shipments` `{"destination": "Riyadh"}` | write |
| GET | `/api/v1/shipments/<id>` | read |
| PATCH | `/api/v1/shipments/<id>/status` `{"status": "IN_TRANSIT", "note": "..."}` | write |
| GET | `/api/v1/shipments/<id>/events` (tracking history) | read |
| GET | `/healthz` (liveness) · `/readyz` (readiness, checks the database) | none |

- **Authentication** (who are you?): every `/api/v1` call needs a Bearer token → `401` if missing or wrong.
- **Authorization** (what may you do?): `API_READ_TOKEN` can only read → `403` on writes; `API_TOKEN` can read and write.
- Status changes follow rules (`CREATED → IN_TRANSIT → OUT_FOR_DELIVERY → DELIVERED`, …); an invalid change returns `409`.
- Data is in **PostgreSQL**, shared by every replica; the schema is versioned with **Alembic** migrations.
- `/metrics` is scraped inside the cluster and is **not** exposed by the Ingress.

## Repository layout
| Path | Phase | What it contains |
|---|---|---|
| `app/` | 0 | Flask API, SQLAlchemy models, Alembic migrations, 50 tests, hardened multi-stage Dockerfile |
| `scripts/validate-env.sh` | 0 | Checks every tool on the Kali control machine |
| `ansible/` | 1 | Inventory, `site.yml`, roles: `common`, `security_baseline` (SSH, UFW, fail2ban, auditd), `docker` |
| `k8s/base/` | 2 | Namespace (Pod Security `restricted`), ConfigMap, Deployment, Service, PostgreSQL StatefulSet |
| `k8s/advanced/` | 3 | Traefik Ingress, RBAC, default-deny NetworkPolicies, HPA + PDB, ResourceQuota/LimitRange |
| `helm/secureship/` | 4 | Chart with dev/prod values, PostgreSQL, HPA, PDB, NetworkPolicies, ServiceMonitor, Vault annotations |
| `security/` | 5 | `scan.sh` (same gates as Jenkins), custom Semgrep rules, Checkov config |
| `Jenkinsfile`, `ci/`, `jenkins/` | 6 | Pipeline, isolated tool runner, local Jenkins (Docker Compose) |
| `gitops/argocd/` | 7 | AppProject, auto-sync dev app, manual-sync prod app |
| `monitoring/` | 8 | kube-prometheus-stack values, alert rules, Golden Signals dashboard (per namespace) |
| `vault/` | 9 | Vault Helm values, least-privilege policy, init/unseal/K8s-auth script |
| `sre/` | 10 | SLOs, burn-rate alerts, k6 load test, chaos experiments + results, DR runbook |
| `docs/` | 11 | Roadmap, architecture, runbook, interview questions, post-mortem, [audit](docs/AUDIT.md) |

## Quick start (local, free)
```bash
make validate        # Phase 0 - tools present?
make test            # unit tests (in Docker)
make kind-up         # 3-node cluster with Calico
make k8s-advanced    # raw manifests (app + PostgreSQL) + Traefik, metrics-server, RBAC, NetworkPolicies...
make helm-dev        # build image, load into kind, helm install into secureship-dev
echo "127.0.0.1 secureship.local dev.secureship.local prod.secureship.local" | sudo tee -a /etc/hosts
curl http://secureship.local/readyz
TOKEN=$(kubectl -n secureship get secret secureship-secret -o jsonpath='{.data.API_TOKEN}' | base64 -d)
curl -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' -d '{"destination":"Riyadh"}' http://secureship.local/api/v1/shipments
make help            # every other target
```

## Roadmap
Each phase is documented in **[docs/ROADMAP.md](docs/ROADMAP.md)** with goals, commands and a "done" checklist.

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
| 10 | SRE & Reliability Engineering | ✅ |
| 11 | Portfolio & Interview Preparation | ✅ |

## Security highlights
- API: authentication on every endpoint, read/write scopes, fail-closed when no token is configured, constant-time token checks
- Non-root, read-only root filesystem, all capabilities dropped, seccomp `RuntimeDefault` (app **and** PostgreSQL)
- Pod Security Admission `restricted`, default-deny NetworkPolicies (only the app may reach the database), least-privilege RBAC
- Pipeline blocks on leaked secrets, SAST findings, HIGH/CRITICAL CVEs and config misconfigurations; SBOM per build
- CI tools are pinned and get a **copy** of the code only (no Jenkins credentials, no Docker socket); Git token never on a command line
- Secrets in Vault (Kubernetes auth, read-only policy) or mounted Secret files – never in Git, never in the image

## Results (measured on kind, 3 nodes)
> Re-measured on 2026-12-14 with PostgreSQL and read/write tokens. Older numbers (in-memory app) are kept in [sre/chaos/RESULTS.md](sre/chaos/RESULTS.md).

| Area | Result |
|---|---|
| CI/CD | Jenkins: secrets, SAST, SCA, IaC, image scan, SBOM, push, GitOps bump - all gated |
| GitOps | Argo CD auto-sync; manual drift self-healed in ~1s |
| API | 401 without token, 403 for read token on writes, data survives pod restarts (checked on the cluster) |
| Secrets | Vault Agent injection, Kubernetes auth, least-privilege policy, rotation without rebuild |
| Load test | 20 VUs, 103 req/s, p95 172 ms, 0.00% errors (each request writes/reads PostgreSQL) |
| Chaos | 4 pods killed under load: 2 replicas + PDB + preStop = **0 errors** of 1780 (p95 16 ms); 1 replica = 24% errors (in-memory run) - see [RESULTS](sre/chaos/RESULTS.md) |
| DR | Cluster rebuilt from Git, RTO 42s |
| Post-mortem | [Memory-pressure incident](docs/postmortems/2026-12-05-memory-pressure.md) |

