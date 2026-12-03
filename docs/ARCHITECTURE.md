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
  G->>J: webhook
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

## 3. AWS (Phase 10)
```mermaid
flowchart TB
  inet((Internet)) --> alb[ALB · HTTPS · ACM cert]
  subgraph vpc[VPC 10.20.0.0/16 · 2 AZs · flow logs]
    subgraph pub[Public subnets]
      alb
      nat[NAT gateway ×1]
    end
    subgraph priv[Private subnets]
      ng[EKS managed node group<br/>t3.medium SPOT · IMDSv2 · encrypted gp3]
    end
  end
  cp[EKS control plane<br/>API restricted to admin IP · audit logs · KMS secrets] --- ng
  alb --> ng
  ng --> nat --> inet
  ng -->|IRSA| ecr[(ECR · immutable tags · scan on push)]
  budget[AWS Budget alert] -.-> you((You))
```

## 4. Key design decisions
| Decision | Why | Trade-off |
|---|---|---|
| kind locally, EKS later | Learn for free; cloud only for the final proof | kind lacks cloud LBs/IAM |
| Calico on kind | kindnet does not enforce NetworkPolicy | Extra install step |
| Traefik ingress | ingress-nginx was retired by the Kubernetes project in 2026 | Traefik CRDs for middlewares |
| Jenkins + Argo CD | Jenkins is still very common in Gulf enterprises/banks; Argo CD is the GitOps standard | Two tools to run |
| Vault agent injector | No secrets in Git or etcd; works on any cluster | Sidecar per pod |
| Single NAT gateway, SPOT nodes | Lab cost | Not HA – document it, don't hide it |
| In-memory data store | Keeps focus on the platform | Stretch goal: RDS PostgreSQL |
