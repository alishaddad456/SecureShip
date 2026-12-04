# SecureShip - one command per step.  `make help` lists everything.
SHELL := /bin/bash
CLUSTER   ?= secureship
IMAGE     ?= secureship:local
NS        ?= secureship
DEV_NS    ?= secureship-dev
CALICO_VERSION ?= v3.29.1

.DEFAULT_GOAL := help
help: ## Show this help
	@grep -E '^[a-zA-Z0-9_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN{FS=":.*?## "}{printf "  \033[36m%-20s\033[0m %s\n",$$1,$$2}'

## ---------- Phase 0: preparation ----------
validate: ## Check all required tools on the Kali control machine
	@bash scripts/validate-env.sh

test: ## Run unit tests with coverage
	cd app && python3 -m pytest -q --cov=app --cov-report=term-missing

run: ## Run the app locally in Docker on :8080
	docker run --rm -p 8080:8080 $(IMAGE)

build: ## Build the container image
	docker build -t $(IMAGE) app/

## ---------- Phase 1: Ansible ----------
ansible-deps: ## Install Ansible collections
	cd ansible && ansible-galaxy collection install -r requirements.yml

ansible-check: ## Dry-run the playbook
	cd ansible && ansible-playbook site.yml --check --diff

ansible-apply: ## Apply the playbook
	cd ansible && ansible-playbook site.yml

## ---------- Phase 2/3: Kubernetes ----------
kind-up: ## Create a 3-node kind cluster with Calico (NetworkPolicy support)
	kind create cluster --config k8s/kind-config.yaml
	kubectl apply -f https://raw.githubusercontent.com/projectcalico/calico/$(CALICO_VERSION)/manifests/calico.yaml
	kubectl -n kube-system rollout status ds/calico-node --timeout=900s

kind-down: ## Delete the kind cluster
	kind delete cluster --name $(CLUSTER)

kind-load: build ## Build and load the image into kind
	kind load docker-image $(IMAGE) --name $(CLUSTER)

k8s-base: kind-load ## Phase 2: deploy raw manifests
	kubectl apply -f k8s/base/00-namespace.yaml -f k8s/base/01-configmap.yaml
	kubectl -n $(NS) get secret secureship-secret >/dev/null 2>&1 || \
	  kubectl -n $(NS) create secret generic secureship-secret --from-literal=API_TOKEN=$$(openssl rand -hex 24)
	kubectl apply -f k8s/base/03-deployment.yaml -f k8s/base/04-service.yaml
	kubectl -n $(NS) rollout status deploy/secureship

metrics-server: ## Install metrics-server (needed for HPA)
	helm repo add metrics-server https://kubernetes-sigs.github.io/metrics-server/ >/dev/null; helm repo update >/dev/null
	helm upgrade --install metrics-server metrics-server/metrics-server -n kube-system \
	  --set args={--kubelet-insecure-tls}

ingress-install: ## Install Traefik ingress controller
	helm repo add traefik https://traefik.github.io/charts >/dev/null; helm repo update >/dev/null
	helm upgrade --install traefik traefik/traefik -n traefik --create-namespace -f k8s/traefik-values.yaml --wait

k8s-advanced: k8s-base ingress-install metrics-server ## Phase 3: ingress, RBAC, netpol, HPA, quotas, storage
	kubectl apply -f k8s/advanced/

## ---------- Phase 4: Helm ----------
helm-lint: ## Lint and render the chart
	helm lint helm/secureship -f helm/secureship/values-dev.yaml
	helm template secureship helm/secureship -f helm/secureship/values-dev.yaml > /dev/null && echo "render OK"

helm-dev: kind-load ## Install chart into the dev namespace
	kubectl create ns $(DEV_NS) --dry-run=client -o yaml | kubectl apply -f -
	kubectl -n $(DEV_NS) get secret secureship-secret >/dev/null 2>&1 || \
	  kubectl -n $(DEV_NS) create secret generic secureship-secret --from-literal=API_TOKEN=$$(openssl rand -hex 24)
	helm upgrade --install secureship helm/secureship -n $(DEV_NS) \
	  -f helm/secureship/values.yaml -f helm/secureship/values-dev.yaml --wait

## ---------- Phase 5: DevSecOps ----------
scan: ## Run all security scanners (gitleaks, semgrep, pip-audit, trivy, checkov)
	bash security/scan.sh $(IMAGE)

## ---------- Phase 6: CI/CD ----------
jenkins-up: ## Start local Jenkins on http://localhost:8081
	DOCKER_GID=$$(getent group docker | cut -d: -f3) docker compose -f jenkins/docker-compose.yml up -d --build
	@echo "Admin password:"; sleep 20; docker exec jenkins cat /var/jenkins_home/secrets/initialAdminPassword

## ---------- Phase 7: GitOps ----------
argocd-install: ## Install Argo CD and the SecureShip apps
	kubectl create ns argocd --dry-run=client -o yaml | kubectl apply -f -
	kubectl apply -n argocd --server-side -f https://raw.githubusercontent.com/argoproj/argo-cd/stable/manifests/install.yaml
	kubectl -n argocd rollout status deploy/argocd-server --timeout=900s
	kubectl apply -f gitops/argocd/project.yaml -f gitops/argocd/app-dev.yaml
	@echo "UI: kubectl -n argocd port-forward svc/argocd-server 8443:443  (user: admin)"
	@echo -n "Password: "; kubectl -n argocd get secret argocd-initial-admin-secret -o jsonpath='{.data.password}' | base64 -d; echo

## ---------- Phase 8: Monitoring ----------
monitoring-install: ## Install Prometheus + Grafana + alert rules + dashboard
	helm repo add prometheus-community https://prometheus-community.github.io/helm-charts >/dev/null; helm repo update >/dev/null
	helm upgrade --install kube-prometheus-stack prometheus-community/kube-prometheus-stack \
	  -n monitoring --create-namespace -f monitoring/kube-prometheus-values.yaml --wait --timeout 10m
	kubectl apply -f monitoring/alert-rules.yaml -f monitoring/dashboards/ -f sre/slo-rules.yaml
	@echo "Grafana: kubectl -n monitoring port-forward svc/kube-prometheus-stack-grafana 3000:80"
	@echo -n "Password: "; kubectl -n monitoring get secret kube-prometheus-stack-grafana -o jsonpath='{.data.admin-password}' | base64 -d; echo

## ---------- Phase 9: Vault ----------
vault-install: ## Install Vault and configure Kubernetes auth + app secret
	helm repo add hashicorp https://helm.releases.hashicorp.com >/dev/null; helm repo update >/dev/null
	helm upgrade --install vault hashicorp/vault -n vault --create-namespace -f vault/values.yaml
	APP_NS=$(DEV_NS) bash vault/setup.sh

## ---------- Phase 10: AWS ----------
tf-init: ## terraform init + validate (EKS)
	cd terraform/eks && terraform init && terraform fmt -check && terraform validate

tf-plan: ## terraform plan (no cost)
	cd terraform/eks && terraform plan -out tfplan

tf-apply: ## terraform apply  ** STARTS BILLING **
	@read -p "This creates billable AWS resources. Type 'yes' to continue: " a && [ "$$a" = yes ]
	cd terraform/eks && terraform apply tfplan

tf-destroy: ## terraform destroy - run when you finish a session!
	cd terraform/eks && terraform destroy

## ---------- Phase 11: SRE ----------
loadtest: ## Run the k6 load test against dev.secureship.local
	k6 run sre/k6/load-test.js

chaos-pods: ## Kill random pods while load test runs
	NS=$(DEV_NS) bash sre/chaos/pod-kill.sh

## ---------- everything local ----------
all-local: validate test kind-up helm-dev k8s-advanced monitoring-install argocd-install ## Full local stack

.PHONY: help validate test run build ansible-deps ansible-check ansible-apply kind-up kind-down kind-load \
	k8s-base metrics-server ingress-install k8s-advanced helm-lint helm-dev scan jenkins-up argocd-install \
	monitoring-install vault-install tf-init tf-plan tf-apply tf-destroy loadtest chaos-pods all-local
