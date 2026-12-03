# SecureShip Roadmap – step by step

Each phase: **Goal → Do → Prove it (screenshots) → Done when**. Commit at the end of every phase
with a clear message (`feat(phase-3): network policies and HPA`) – recruiters do look at history.

Suggested pace: 1 phase per week alongside job applications (~3 months total).

---

## Phase 0 – Preparation
**Goal:** a reproducible workstation and a clean repository.

**Do**
```bash
sudo apt update && sudo apt install -y git docker.io ansible python3-venv pipx make
sudo usermod -aG docker $USER && newgrp docker
ssh-keygen -t ed25519 -C "you@example.com"
git init && git add . && git commit -m "chore: initial SecureShip skeleton"
gh repo create secureship --public --source . --push      # or create on github.com
pip install pre-commit && pre-commit install
make validate            # install anything marked MISS
python3 -m venv .venv && . .venv/bin/activate && pip install -r app/requirements-dev.txt
make test && make build && make run      # curl localhost:8080/healthz
```
**Prove it:** `make validate` all green · `pytest` output · `docker images | grep secureship`
**Done when:** ☐ repo on GitHub ☐ tests pass ☐ image runs as UID 10001 (`docker run --rm secureship:local id`)

---

## Phase 1 – Ansible Automation
**Goal:** configure Linux servers repeatably and securely.

**Do**
1. Create 1–2 Ubuntu VMs (VirtualBox/Multipass) and add them to `ansible/inventory/hosts.ini`.
2. `ssh-copy-id ubuntu@VM_IP`, then `ansible all -m ping`.
3. `make ansible-deps && make ansible-check` then `make ansible-apply`.
4. Run it **again** – it must report `changed=0` (idempotency).
5. Verify: `ssh root@VM` refused · `sudo ufw status` · `sudo fail2ban-client status sshd` · `docker run hello-world`.

**Stretch:** add `ansible-lint`; encrypt a var with `ansible-vault`; add a `molecule` test.
**Done when:** ☐ second run `changed=0` ☐ root/password SSH disabled ☐ Docker installed by the role

---

## Phase 2 – Kubernetes Fundamentals
**Goal:** understand the core objects by deploying them by hand.

**Do**
```bash
make kind-up && kubectl get nodes -o wide
make k8s-base
kubectl -n secureship get all
kubectl -n secureship port-forward svc/secureship 8080:80 &
curl -X POST localhost:8080/api/v1/shipments -H "Authorization: Bearer $(kubectl -n secureship get secret secureship-secret -o jsonpath='{.data.API_TOKEN}' | base64 -d)" -H 'Content-Type: application/json' -d '{"destination":"Riyadh"}'
```
Experiments (write down what you observe):
- `kubectl delete pod` one replica → Deployment recreates it
- Change `LOG_LEVEL` in the ConfigMap → nothing changes until `kubectl rollout restart`
- `kubectl set image ... :doesnotexist` → `ImagePullBackOff`; `kubectl rollout undo`
- Try running a root container in the namespace → rejected by Pod Security Admission

**Done when:** ☐ you can explain Pod vs Deployment vs ReplicaSet vs Service ☐ rollback demonstrated

---

## Phase 3 – Advanced Kubernetes
**Goal:** production features: routing, isolation, limits, scaling, storage.

**Do**
```bash
make k8s-advanced
echo "127.0.0.1 secureship.local dev.secureship.local" | sudo tee -a /etc/hosts && curl -I http://secureship.local/healthz
# RBAC
kubectl auth can-i delete deployments -n secureship --as=system:serviceaccount:secureship:developer   # no
kubectl auth can-i patch deployments  -n secureship --as=system:serviceaccount:secureship:developer   # yes
# NetworkPolicy: this must time out
kubectl run np-test --rm -it --image=busybox:1.37 -n default -- wget -qO- -T 3 http://secureship.secureship
# HPA
kubectl -n secureship get hpa -w      # while running: k6 run -e BASE_URL=http://secureship.local sre/k6/load-test.js
# Storage
kubectl -n secureship delete pod audit-writer-0 && kubectl -n secureship exec audit-writer-0 -- tail /data/audit.log
```
**Done when:** ☐ ingress works ☐ netpol blocks other namespaces ☐ HPA scales > 2 ☐ data survives pod deletion

---

## Phase 4 – Helm
**Goal:** package the app once, deploy to many environments.

**Do**
```bash
make helm-lint
helm template secureship helm/secureship -f helm/secureship/values-prod.yaml | less   # compare to dev
make helm-dev
helm -n secureship-dev history secureship
helm -n secureship-dev upgrade secureship helm/secureship -f helm/secureship/values-dev.yaml --set replicaCount=3
helm -n secureship-dev rollback secureship 1
```
**Done when:** ☐ dev and prod render differently from one chart ☐ upgrade + rollback shown

---

## Phase 5 – DevSecOps Security
**Goal:** shift security left and prove the gates work.

**Do**
1. `make build && make scan` – read every report in `reports/`.
2. **Break it on purpose** (on a branch) and capture the failing scan:
   - add `PASSWORD = "hunter2"` to `app.py` → Semgrep + gitleaks fail
   - change base image to `python:3.8` → Trivy reports CVEs
   - remove `runAsNonRoot` from the chart → Checkov fails
3. Fix, re-scan, keep both screenshots (before/after) – this is your best interview story.
4. Optional: install Kyverno and apply `security/policies/` – try deploying `nginx:latest`.

**Done when:** ☐ clean scan ☐ 3 documented "caught it" examples ☐ SBOM generated

---

## Phase 6 – CI/CD Pipeline
**Goal:** every push is tested, scanned, built and published automatically.

**Do**
1. `make jenkins-up` → http://localhost:8081, install suggested plugins.
2. Credentials: `registry-creds` (Docker Hub token), `gitops-token` (GitHub fine-grained PAT, contents: write).
3. New **Multibranch Pipeline** → your GitHub repo → it finds the `Jenkinsfile`.
4. For webhooks from GitHub to your laptop use `ngrok http 8081` or poll SCM every 5 min.
5. Replace `YOUR_DOCKERHUB_USER` in the Jenkinsfile with your Docker Hub username.

**Done when:** ☐ green pipeline with all stages ☐ a red pipeline blocked by a security gate ☐ image in the registry ☐ Jenkins commit bumped `values-dev.yaml`

---

## Phase 7 – GitOps with Argo CD
**Goal:** Git is the single source of truth; the cluster converges to it.

From this phase on, **Git is the only way to change `secureship-dev`**. Argo CD's self-heal
reverts anything done with `kubectl` or `helm --set`. Hand the release over to Argo CD first:

**Do**
```bash
helm -n secureship-dev uninstall secureship      # Argo CD recreates it from Git
make argocd-install
kubectl -n argocd port-forward svc/argocd-server 8443:443   # https://localhost:8443
```
- Push a change to `values-dev.yaml` → watch Argo CD sync it.
- **Drift test:** `kubectl -n secureship-dev scale deploy/secureship --replicas=0` → Argo CD self-heals.
- **Rollback:** `git revert` the last tag bump → the old version comes back.
- Apply `app-prod.yaml` and promote with a PR + manual sync.

**Done when:** ☐ full flow: commit → Jenkins → registry → Git bump → Argo CD → new pods ☐ drift corrected

---

## Phase 8 – Monitoring & Observability
**Goal:** see the four golden signals and get alerted before users complain.

**Do**
```bash
make monitoring-install
# GitOps way: set `serviceMonitor: { enabled: true }` in helm/secureship/values-dev.yaml, commit, push
kubectl -n monitoring port-forward svc/kube-prometheus-stack-grafana 3000:80
kubectl -n monitoring port-forward svc/kube-prometheus-stack-prometheus 9090:9090
```
- Open dashboard **SecureShip – Golden Signals**; run `make loadtest` to fill it.
- In Prometheus → *Status → Targets*: SecureShip is `UP`.
- Trigger `SecureShipDown`: `kubectl -n secureship-dev scale deploy/secureship --replicas=0` (pause Argo auto-sync first).
- Add your Slack webhook and receive the alert.

**Done when:** ☐ dashboard screenshot under load ☐ an alert fired and resolved

---

## Phase 9 – Secrets Management
**Goal:** no secret lives in Git or in plain Kubernetes Secrets.

**Do**
```bash
make vault-install                      # init, unseal, kv-v2, k8s auth, policy, role
# GitOps way: set `vault: { enabled: true }` in helm/secureship/values-dev.yaml, commit, push
kubectl -n secureship-dev get pod -l app.kubernetes.io/name=secureship -o jsonpath='{.items[0].spec.containers[*].name}'  # app vault-agent
```
- Rotate the token in Vault, restart the deployment, confirm the old token now returns 401.
- Try reading another path with the app's role → `permission denied`.
- Explain: why Vault > K8s Secrets (base64 ≠ encryption, audit log, dynamic secrets, TTLs).

**Stretch:** External Secrets Operator; Vault dynamic DB credentials; auto-unseal with AWS KMS.
**Done when:** ☐ app reads secret from `/vault/secrets` ☐ rotation demonstrated ☐ policy denial shown

---

## Phase 10 – AWS EKS 💰
**Goal:** run the same platform on real cloud infrastructure, safely and cheaply.

**Cost (estimate, check the AWS pricing page for your region):** EKS control plane ~$0.10/h ·
NAT gateway ~$0.05/h + data · 2× t3.medium SPOT ~$0.03/h · ALB ~$0.03/h →
**roughly $0.20–0.25/hour ≈ $5–6 per 24 h.** Build → demo → screenshot → **destroy the same day.**

**Do**
```bash
aws configure                      # IAM user with MFA - never the root account
cd terraform/eks && cp terraform.tfvars.example terraform.tfvars   # set admin_cidrs to YOUR_IP/32
make tf-init && make tf-plan       # free - review it
make tf-apply                      # billing starts (~15 min)
aws eks update-kubeconfig --region me-central-1 --name secureship-eks
# push image to ECR
aws ecr get-login-password | docker login --username AWS --password-stdin ACCOUNT_ID.dkr.ecr.me-central-1.amazonaws.com
docker tag secureship:local ACCOUNT_ID.dkr.ecr.me-central-1.amazonaws.com/secureship:1.0.0 && docker push $_
# AWS Load Balancer Controller (role ARN from terraform output)
helm repo add eks https://aws.github.io/eks-charts
helm install aws-load-balancer-controller eks/aws-load-balancer-controller -n kube-system \
  --set clusterName=secureship-eks \
  --set serviceAccount.annotations."eks\.amazonaws\.com/role-arn"=$(terraform output -raw lb_controller_role_arn)
helm upgrade --install secureship helm/secureship -n secureship-prod --create-namespace \
  -f helm/secureship/values.yaml -f helm/secureship/values-prod.yaml --set vault.enabled=false
make tf-destroy                    # ALWAYS. Delete Ingress/LoadBalancers first so ALBs don't block VPC deletion.
```
**Done when:** ☐ app reachable via ALB ☐ ECR scan results screenshot ☐ `terraform destroy` completed ☐ bill checked

---

## Phase 11 – SRE & Reliability Engineering
**Goal:** define reliability with numbers and prove the system meets them.

**Do** (read `sre/SLO.md` first)
1. Apply burn-rate rules (done by `make monitoring-install`).
2. Baseline: `make loadtest` → save the k6 summary (thresholds = SLOs).
3. Chaos: run `make chaos-pods` **during** a load test → did availability stay ≥ 99.5 %?
4. Remove the PDB / set replicas=1 and repeat → show the SLO breach. That contrast is the lesson.
5. DR drill from `sre/dr/DR.md`; record RPO/RTO in the drill log.
6. Write one blameless post-mortem in `docs/postmortems/` for whatever broke.

**Done when:** ☐ k6 report ☐ chaos result with/without PDB ☐ DR drill timings ☐ 1 post-mortem

---

## Phase 12 – Portfolio & Interview Preparation
**Goal:** turn the work into something a recruiter understands in 60 seconds.

**Do**
- Screenshots into `docs/screenshots/` (Jenkins stages, Argo CD tree, Grafana under load, Trivy fail, Vault UI, AWS console).
- Architecture diagram: render the Mermaid in README or redraw in draw.io / Excalidraw.
- Record a **5-minute demo video**: commit → pipeline → Argo CD → Grafana → chaos.
- Update README status table; pin the repo on GitHub; add to LinkedIn "Projects" + a post per milestone.
- Practise `docs/INTERVIEW.md` out loud. Use STAR: Situation, Task, Action, Result.
- Certifications that pair well for KSA/UAE junior roles: AWS Cloud Practitioner → SAA, CKA, Terraform Associate.

**Done when:** ☐ README with screenshots ☐ demo video link ☐ can answer every question in INTERVIEW.md
