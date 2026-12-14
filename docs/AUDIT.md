# SecureShip – code review findings and fixes (2026-12-14)

A full review of the repository: every finding names the file, the problem, why it matters,
and what changed. **Status** is honest: *Fixed in code* means the change is in Git and unit-tested;
*Verified on cluster* is ticked only after it has been run on kind.

## Scope change
The project is now **DevOps-only on a local kind cluster**. The AWS side (Terraform for VPC/EKS/ECR)
was never applied and has been removed, together with tools that duplicated another tool's job.

| Removed | Why |
|---|---|
| `terraform/eks/` (VPC, EKS, ECR, budget) | Out of scope: no cloud. Never applied. |
| Kyverno policies | Pod Security Admission `restricted` already enforces the same pod rules |
| Velero + MinIO | Never run. DR = rebuild from Git (measured, 42 s) + PostgreSQL `pg_dump` |
| Trivy secret scanning | gitleaks is the secrets scanner |
| pip-audit | Trivy already scans the Python dependencies (SCA) |
| `k8s/advanced/storage.yaml` (busybox StatefulSet) | PostgreSQL is now the real stateful workload |

One tool per job now: **gitleaks** = secrets · **Semgrep** = code · **Trivy** = dependencies + image + SBOM · **Checkov** = configuration.

## Findings
| ID | Severity | File | Problem | Fix | Status |
|---|---|---|---|---|---|
| H1 | High | `app/app.py` | Data in a Python dict: lost on restart, different on every replica | PostgreSQL (StatefulSet + PV), SQLAlchemy models, Alembic migrations with an advisory lock, `/readyz` checks the DB | Fixed · ✅ cluster: dev + secureship run on PostgreSQL; a shipment survived a pod restart (2026-12-14) |
| H2 | High | `app/app.py` | GET endpoints had no authentication – anyone could list all shipments | `@require("read"/"write")` on every `/api/v1` endpoint, 401 + `WWW-Authenticate` | Fixed · ✅ cluster: no token → 401 |
| M6 | Medium | `app/app.py` | One shared token, no authorization | Read token (`API_READ_TOKEN`) vs read+write token (`API_TOKEN`) → 403 | Fixed · ✅ cluster: read token on POST → 403, write token → 201 |
| H3 | High | `helm/.../deployment.yaml`, ROADMAP | `optional: true` let pods start with no `API_TOKEN`; EKS steps disabled Vault | Secret is required; prod uses Vault; Vault role covers dev + prod | Fixed · ✅ dev: Vault agent injects both tokens (pod 2/2) ☐ prod not deployed yet |
| H4 | High | `Jenkinsfile` | `--volumes-from jenkins` exposed Jenkins credentials to unpinned third-party images | `ci/run-isolated.sh` copies only the code; all tool images pinned; Trivy reads an image tar instead of the Docker socket | Fixed · ✅ Jenkins build #5 ran every scan in isolated containers |
| M1 | Medium | `Jenkinsfile` | GitHub token inside the push URL (visible in `ps`/errors) | `GIT_ASKPASS` helper reads it from the environment | Fixed · ✅ Jenkins build #5 pushed with it (commit `e74d5b7`) |
| M3 | Medium | `sre/slo-rules.yaml`, alerts, dashboard | SLOs mixed all namespaces into one number | `sum by (namespace)`; dashboard namespace selector | Fixed in code ☐ cluster |
| M4 | Medium | `monitoring/kube-prometheus-values.yaml` | Alerts sent to a fake Slack URL | Webhook from a Secret file (`api_url_file`), `make alert-test` | Fixed in code ☐ Slack test |
| M5 | Medium | Ingress (Helm + raw) | `/metrics` public | Only `/api`, `/healthz`, `/readyz` are routed | Fixed in code ☐ cluster |
| L1 | Low | `Jenkinsfile` | No check that the deploy worked | "Verify dev deployment" stage waits until `/readyz` reports the new tag | Fixed in code ☐ Jenkins run |
| L2 | Low | `Jenkinsfile` | Registry/repo hard-coded | Overridable via Jenkins global env vars | Fixed in code |
| L3 | Low | `app/app.py` | "JSON" logs built with string formatting | Real JSON formatter + `X-Request-ID` | Fixed in code |
| L4 | Low | `app/app.py` | No status updates or history | `PATCH /status` with transition rules (409), `/events` history | Fixed in code |
| L6 | Low | `security/scan.sh` | Skipped gitleaks and the image scan when missing, yet still printed "All scans passed" (false green) | Checks every tool first (exit 2 if missing); a missing image or a failed SBOM now fails the run | Fixed · tested: missing tools → 2, no image → 1, leak → 1, all OK → 0 |
| L7 | Low | `app/migrations/env.py`, tests | Database connections left open (ResourceWarning) | `engine.dispose()` after migrations; tests close their engines | Fixed · tests run clean with warnings as errors |
| L5 | Low | `values-dev.yaml` | Dev ran an old image | Next Jenkins build deploys the new code | ✅ build #5 set tag `5-0cc1d39`; dev pods run it |

## How the fixes were tested (before pushing)
- `pytest`: 49 passed, 1 skipped (PostgreSQL test runs when `TEST_POSTGRES_URL` is set) – 94 % coverage. With PostgreSQL 16: 50 passed. No warnings.
- Real PostgreSQL 16: API on two app processes ("pods") – created on A, read/updated on B; read token → 403; no token → 401.
- Database outage: `/readyz` 503, `/healthz` 200 (no restart loop), API 503 JSON; recovered by itself when PostgreSQL returned.
- Migration race: 3 processes migrated an empty database at the same time → all succeeded, migration ran once.

## Checked on the cluster (2026-12-14)
- Dev (`5-0cc1d39`, Vault on): no token → 401, read token on POST → 403, write token → 201; the shipment was still there after `rollout restart`.
- Chaos A (secureship, 2 replicas + PDB, 4 pod kills): 0 failed of 1780 requests, p95 16 ms.
- Load (dev, 1 replica, 20 VUs, 1 min): 103 req/s, 0 failed of 6268, p95 172 ms.
- Found and fixed while upgrading: `make k8s-base` started the app before the PostgreSQL network rules on a cluster that already had default-deny (rollout timed out).
- Still open: Slack delivery (M4), per-namespace SLO panels (M3) and `/metrics` not routed (M5) not yet checked by hand; "Verify dev deployment" stage result to be confirmed; prod not deployed.

