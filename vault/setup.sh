#!/usr/bin/env bash
# Phase 9 - initialise, unseal and configure Vault for SecureShip.
# Run after:  make vault-install
set -euo pipefail
cd "$(dirname "$0")"
NS=vault
APP_NS=${APP_NS:-secureship-dev}
v() { kubectl -n $NS exec vault-0 -- "$@"; }

echo "Waiting for vault-0 to be running..."
kubectl -n $NS wait --for=jsonpath='{.status.phase}'=Running pod/vault-0 --timeout=180s

if ! v vault status -format=json 2>/dev/null | grep -q '"initialized": true'; then
  echo "Initialising Vault (1 key share - lab only; use 5/3 + auto-unseal via AWS KMS in prod)"
  v vault operator init -key-shares=1 -key-threshold=1 -format=json > vault-init.json
  chmod 600 vault-init.json
  echo "Saved unseal key + root token to vault/vault-init.json (git-ignored). Keep it safe!"
fi

UNSEAL_KEY=$(python3 -c 'import json;print(json.load(open("vault-init.json"))["unseal_keys_b64"][0])')
ROOT_TOKEN=$(python3 -c 'import json;print(json.load(open("vault-init.json"))["root_token"])')
v vault operator unseal "$UNSEAL_KEY" >/dev/null && echo "Vault unsealed."

vt() { kubectl -n $NS exec -i vault-0 -- env VAULT_TOKEN="$ROOT_TOKEN" vault "$@"; }

vt secrets enable -path=secret kv-v2 2>/dev/null || echo "kv-v2 already enabled"
vt kv put secret/secureship/app API_TOKEN="$(openssl rand -hex 24)"

vt auth enable kubernetes 2>/dev/null || echo "kubernetes auth already enabled"
vt write auth/kubernetes/config kubernetes_host="https://kubernetes.default.svc:443"

vt policy write secureship - < secureship-policy.hcl
vt write auth/kubernetes/role/secureship \
  bound_service_account_names=secureship \
  bound_service_account_namespaces="$APP_NS" \
  policies=secureship \
  ttl=1h

echo
echo "Done. Deploy the app with vault.enabled=true, e.g.:"
echo "  helm upgrade --install secureship helm/secureship -n $APP_NS -f helm/secureship/values-dev.yaml --set vault.enabled=true"
echo "Verify: kubectl -n $APP_NS exec deploy/secureship -c app -- cat /vault/secrets/app.env"
echo "Rotate: vt kv put secret/secureship/app API_TOKEN=... then: kubectl -n $APP_NS rollout restart deploy/secureship"
