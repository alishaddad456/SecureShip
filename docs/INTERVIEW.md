# Interview Preparation – questions this project lets you answer

Answer with **your project** as the example. Short model answers are given; expand them in your own words.

## Your 60-second pitch
> "I built SecureShip, a secure delivery platform for a small API. Code goes through a Jenkins
> pipeline with tests, secret scanning, SAST, dependency and image scanning; the image is pushed
> and Jenkins updates a Helm values file in Git. Argo CD deploys it to Kubernetes and reverts any
> drift. Secrets come from Vault, Prometheus and Grafana track SLOs with burn-rate alerts, and I
> validated reliability with k6 load tests and chaos experiments: with one replica a pod kill broke
> the SLO (24% errors), with two replicas and a PDB it held (0.28%). I rebuilt the cluster from Git
> in 42 seconds and wrote a blameless post-mortem for a real memory-pressure incident."

## Linux
1. **A pod won't start – where do you look?** `kubectl describe pod` (events: image pull, probes, scheduling), then `kubectl logs` (and `--previous` after a restart). Example: my app kept restarting because a default-deny NetworkPolicy blocked port 5432 – the logs showed it waiting for the database.
2. **How do you find what is using a port?** `ss -tlnp | grep 8080` – Jenkins ran on 8081 because 8080 was already taken.
3. **Why does the image run as UID 10001?** If an attacker breaks into the app they are not root; with a read-only root filesystem and dropped capabilities they can change very little.
4. **What happens when Kubernetes stops a pod?** It sends SIGTERM, waits up to the grace period, then SIGKILL. My preStop sleep gives the Service time to stop sending traffic first.

## Docker
5. **Why multi-stage builds?** Smaller image, no build tools in runtime → fewer CVEs.
6. **How do you secure a container?** Non-root UID, read-only root FS, drop capabilities, slim base, patch, scan, pin tags.
7. **CMD vs ENTRYPOINT? COPY vs ADD?**

## Kubernetes
8. **Pod vs Deployment vs StatefulSet?** I used a Deployment for the stateless API, a StatefulSet + PVC for the audit writer.
9. **Liveness vs readiness probe?** Readiness removes the pod from the Service; liveness restarts it.
10. **Service types?** ClusterIP (mine), NodePort, LoadBalancer; Ingress for L7 routing.
11. **How does HPA work?** metrics-server CPU → target 70 % → scales 2–6; I watched it during k6.
12. **What is a NetworkPolicy and what enforces it?** The CNI plugin (Calico on my kind cluster) - plain kindnet would ignore it. I used default-deny + explicit allows.
13. **RBAC: Role vs ClusterRole?** Namespaced vs cluster-wide. Tested with `kubectl auth can-i --as`.
14. **Requests vs limits? What happens on memory limit breach?** Scheduling vs cap; OOMKilled.
15. **Pod stuck in Pending / CrashLoopBackOff / ImagePullBackOff – how do you debug?** `describe`, events, `logs --previous`.
16. **What is a PodDisruptionBudget?** Limits voluntary evictions; my chaos test showed the difference.

## Helm & GitOps
17. **Why Helm?** One chart, many environments via values files; release history and rollback.
18. **What is GitOps? Push vs pull deployment?** Git is the source of truth; Argo CD pulls, so CI needs no cluster credentials.
19. **How does Argo CD handle drift?** `selfHeal: true` – I scaled to 0 manually and it restored replicas.
20. **How do you promote dev → prod?** PR changing the tag in `values-prod.yaml`, manual sync.

## DevSecOps
21. **What is shift-left?** Find issues in the pipeline, not in production.
22. **SAST vs DAST vs SCA?** Code (Semgrep) vs running app (e.g. OWASP ZAP) vs dependencies (Trivy). One tool per job: gitleaks = secrets, Semgrep = code, Trivy = dependencies + image, Checkov = config.
23. **What is an SBOM and why care?** Inventory of components – answer "are we affected by CVE-X?" in minutes.
24. **Give an example of a gate catching something.** (Use your Phase 4 screenshots.)
25. **What would you do about a CRITICAL CVE without a fix?** Assess exploitability, mitigate, document an exception with expiry, monitor.
26. **Pod Security Standards?** privileged / baseline / restricted – my namespace enforces restricted.

## CI/CD
27. **Walk through your pipeline stages.**
28. **How do you store credentials in Jenkins?** Credentials store + `withCredentials`, masked in logs, least-privilege tokens.
29. **Risk of mounting docker.sock?** Root on the host – I accepted it for a lab; prod would use ephemeral K8s agents/Kaniko.

## Secrets
30. **Why not Kubernetes Secrets alone?** base64 isn't encryption; no rotation/audit by default. Vault: policies, audit, TTL, dynamic secrets.
31. **How does the Vault agent injector authenticate?** Pod's ServiceAccount JWT → Vault Kubernetes auth → role bound to SA + namespace → policy.

## Monitoring & SRE
32. **Four golden signals?** Latency, traffic, errors, saturation – my dashboard has one panel each.
33. **SLI vs SLO vs SLA?** See `sre/SLO.md`. 99.5 % ≈ 3.6 h of budget per 30 days.
34. **What is an error budget and how is it used?** Allowed unreliability; drives release decisions.
35. **Why burn-rate alerts instead of "error rate > X"?** Fewer false pages, faster detection of real budget loss.
36. **RPO vs RTO?** Data loss tolerated vs time to restore; my GitOps rebuild drill measured RTO = 42 s. Database backups (pg_dump to a volume) are the next step for RPO.
37. **Describe a blameless post-mortem.**
38. **Toil – what is it and how did you reduce it?** Manual repetitive work → Makefile targets, Jenkins pipeline, GitOps.

## Data & API security
39. **Why did you replace the in-memory store with PostgreSQL?** Each pod had its own copy: a restart lost data and a shipment created on pod A was 404 on pod B. Now all replicas share one database.
40. **Deployment vs StatefulSet?** A StatefulSet gives a stable name (`postgresql-0`) and its own PersistentVolume per pod; the app is stateless, so it stays a Deployment.
41. **How do you run migrations safely with several replicas?** Alembic runs at container start inside a PostgreSQL advisory lock, so pods migrate one at a time; I tested 3 at once.
42. **Authentication vs authorization?** Authn = who you are (valid token, else 401). Authz = what you may do (read token on a write endpoint gets 403).
43. **Why does /readyz check the database but /healthz does not?** A DB outage should stop traffic to the pod (readiness), not restart every pod in a loop (liveness).

## Behavioural (STAR)
44. Tell me about something that broke and how you fixed it.
45. A trade-off you made and would change in production.
46. How do you keep learning? (Phases, certifications, community.)
