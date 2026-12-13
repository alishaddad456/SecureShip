# Disaster Recovery

> **Executed drill (2026-12-05):** cluster deleted and rebuilt from Git with Argo CD - **RTO 42s**.

## What protects what
| Layer | Where it lives | How it comes back |
|---|---|---|
| Desired state (Deployments, Services, policies) | Git | Argo CD re-applies everything to a new cluster |
| Container images | Docker Hub (immutable tags) | Pulled again by the new cluster |
| App secrets | Vault / Kubernetes Secrets | `make secrets` / `vault/setup.sh` (Vault keys in `vault/vault-init.json`, backed up offline) |
| Shipment data | PostgreSQL PersistentVolume | **Database backup** (below) - Git cannot restore data |

## 1. Rebuild drill (done)
```bash
date; kind delete cluster --name secureship                    # the "disaster"
make kind-up ingress-install argocd-install secrets            # Argo CD pulls everything from Git
kubectl -n secureship-dev rollout status deploy/secureship-dev; date   # RTO = difference
```

## 2. Database backup and restore (next step - sets the RPO)
```bash
# backup
kubectl -n secureship-dev exec secureship-dev-postgresql-0 -- \
  sh -c 'pg_dump -U secureship -d secureship -Fc' > backup-$(date +%F-%H%M).dump
# restore into a fresh database
kubectl -n secureship-dev exec -i secureship-dev-postgresql-0 -- \
  pg_restore -U secureship -d secureship --clean --if-exists < backup-YYYY-MM-DD-HHMM.dump
```
Run the backup on a schedule (a Kubernetes CronJob) to get an RPO; measure restore time for the RTO.

## 3. Drill log
| Date | Scenario | RPO | RTO | Issues found | Fix |
|---|---|---|---|---|---|
| 2026-12-05 | Cluster deleted, rebuilt from Git | n/a (no database yet) | 42 s | — | — |
| | PostgreSQL volume lost, restore from dump | | | | |
