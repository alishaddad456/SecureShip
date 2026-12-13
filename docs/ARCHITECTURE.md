# Architecture

## 1. Delivery flow (CI → GitOps → CD)
```mermaid
sequenceDiagram
  autonumber
  participant D as Developer
  participant G as GitHub
  participant J as Jenkins
  participant R as Registry
  participant A as Argo CD
  participant K as Kubernetes
  D->>G: git push (feature → PR → main)
  G->>J: SCM poll (Jenkins runs locally, so GitHub cannot call it)
  J->>J: pytest · gitleaks · Semgrep · Trivy fs · Checkov
  J->>J: docker build → Trivy image (fail on CRITICAL) → SBOM
  J->>R: push secureship:<build>-<sha>
  J->>G: commit new tag to helm/secureship/values-dev.yaml
  A->>G: poll / webhook detects change
  A->>K: helm render + apply (prune, self-heal)
  K->>R: pull image
  Note over A,K: Manual kubectl changes are reverted (drift correction)
```
Jenkins never holds cluster credentials – it only writes to Git. This **pull-based** model is
the main security benefit of GitOps.

## 2. Runtime (local kind)
```mermaid
flowchart TB
  user((User)) --> traefik[Traefik ingress<br/>rate limit · security headers]
  subgraph ns[ns: secureship-dev · PSA restricted · default-deny netpol]
    traefik --> svc[Service] --> p1[Pod app + vault-agent]
    svc --> p2[Pod app + vault-agent]
    hpa[HPA 2→6] -.-> p1
    pdb[PDB minAvailable 1] -.-> p2
    p1 --> pg[(PostgreSQL StatefulSet<br/>PersistentVolume)]
    p2 --> pg
  end
  subgraph vaultns[ns: vault]
    v[(Vault kv-v2)]
  end
  subgraph mon[ns: monitoring]
    prom[Prometheus] --> graf[Grafana]
    prom --> am[Alertmanager]
  end
  p1 <-->|k8s auth, read-only policy| v
  prom -->|ServiceMonitor /metrics| svc
```

## 3. Key design decisions
| Decision | Why | Trade-off |
|---|---|---|
| kind only (no cloud) | Free, reproducible on one laptop; everything is a DevOps skill, not a cloud bill | No managed load balancer or managed database |
| Calico on kind | kindnet does not enforce NetworkPolicy | Extra install step |
| Traefik ingress | ingress-nginx was retired by the Kubernetes project in 2026 | Traefik CRDs for middlewares |
| Jenkins + Argo CD | Jenkins is still very common in Gulf enterprises/banks; Argo CD is the GitOps standard | Two tools to run |
| Vault agent injector | No secrets in Git or etcd; works on any cluster | Sidecar per pod |
| PostgreSQL StatefulSet + Alembic migrations | All replicas share data; survives pod restarts; schema versioned in Git | Single DB pod = single point of failure (an operator such as CloudNativePG would add replicas) |
| Two API tokens (read / write) | Simple authorization that fits a service-to-service API | No per-user identity (next step: OIDC/JWT) |
| One scanner per job | gitleaks = secrets, Semgrep = code, Trivy = dependencies + image, Checkov = config | Fewer tools to maintain, no duplicate findings |
