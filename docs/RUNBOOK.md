# SecureShip Runbook

## High error rate
**Alert:** `SecureShipHighErrorRate` / `SecureShipErrorBudgetFastBurn`
1. Was there a recent deploy? `kubectl -n secureship-dev rollout history deploy/secureship` and the Argo CD app history.
2. If yes → roll back through Git: `git revert <tag-bump-commit> && git push` (Argo CD syncs). Emergency only: `argocd app rollback secureship-dev`.
3. Logs: `kubectl -n secureship-dev logs -l app.kubernetes.io/name=secureship --tail=200 -c app`
4. Dependencies: Vault reachable? `kubectl -n vault get pods`, `vault status` (sealed after restart?).
5. Record timeline for the post-mortem.

## Error-budget burn
Follow the policy in `sre/SLO.md`. Fast burn = page and act now; slow burn = ticket for next business day.

## Pod CrashLooping
```bash
kubectl -n secureship-dev describe pod <pod>      # events: OOMKilled? probe failed? image pull?
kubectl -n secureship-dev logs <pod> -c app --previous
```
- `OOMKilled` → raise memory limit in values, commit.
- `vault-agent-init` stuck → Vault sealed or role/namespace mismatch: `vault/setup.sh`.

## Vault sealed after restart
```bash
kubectl -n vault exec vault-0 -- vault operator unseal <key from vault/vault-init.json>
```
Real production: 5 key shares + auto-unseal (cloud KMS or Transit), so a restart needs no human.

## Argo CD app OutOfSync / Degraded
`argocd app get secureship-dev` → read the failing resource → fix in Git, never with kubectl.

## Database unavailable
**Alert:** `SecureShipDatabaseErrors` · **Symptom:** `/readyz` returns 503 `{"reason":"database"}`, API returns 503 `database_unavailable`.
```bash
kubectl -n secureship-dev get pods -l app.kubernetes.io/name=secureship-postgresql
kubectl -n secureship-dev logs secureship-dev-postgresql-0 --tail=50
kubectl -n secureship-dev get pvc                      # Pending = no storage
```
- Pods stop receiving traffic (readiness) but are NOT restarted (liveness has no DB check) - by design.
- When PostgreSQL is back, the app reconnects by itself (`pool_pre_ping`) - no restart needed.
- `secureship-db` Secret missing → `make secrets`.

## 401 / 403 from the API
- **401** = no or wrong token. **403** = read-only token used on POST/PATCH.
- Tokens: `kubectl -n secureship get secret secureship-secret -o jsonpath='{.data.API_TOKEN}' | base64 -d`
  (dev with Vault: `vault kv get secret/secureship/app`).
- Every API call returns `X-Request-ID`; search the JSON logs for it.

## Rotate an API token
- Kubernetes Secret: `kubectl -n secureship patch secret secureship-secret --type merge -p '{"stringData":{"API_TOKEN":"<new>"}}'` then `kubectl -n secureship rollout restart deploy/secureship`.
- Vault: `vault kv patch secret/secureship/app API_TOKEN=<new>` then `kubectl -n secureship-dev rollout restart deploy`.

## Alerts are not delivered
```bash
SLACK_WEBHOOK_URL=https://hooks.slack.com/services/... make monitoring-install   # stores it as a Secret
make alert-test                                                                    # fires a test alert
```

## Changed a ConfigMap but the app still uses the old value
Env vars from a ConfigMap are read only when the container starts.
- **Helm (dev/prod):** handled automatically - the `checksum/config` annotation changes, so the pods roll.
- **Raw manifests:** `kubectl -n secureship rollout restart deploy/secureship && kubectl -n secureship rollout status deploy/secureship`

## Planned node maintenance (drain)
The PodDisruptionBudget (`minAvailable: 1`) makes `drain` evict one replica at a time, so the API stays up.
```bash
NODE=$(kubectl -n secureship get pod -l app=secureship -o jsonpath='{.items[0].spec.nodeName}')
kubectl drain "$NODE" --ignore-daemonsets --delete-emptydir-data --pod-selector=app=secureship
kubectl -n secureship get pods -o wide
kubectl uncordon "$NODE"
```
Do not drain the nodes running `vault-0` or `*-postgresql-0` without a plan: their data is on local volumes.
