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
Prod fix: auto-unseal with AWS KMS.

## Argo CD app OutOfSync / Degraded
`argocd app get secureship-dev` → read the failing resource → fix in Git, never with kubectl.

## AWS bill higher than expected
`aws ce get-cost-and-usage` or Cost Explorer → usual suspects: NAT gateway data, forgotten ALB, EBS volumes, EKS still running. Run `make tf-destroy`.
