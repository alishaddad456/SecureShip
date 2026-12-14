#!/usr/bin/env bash
# Phase 8 - initialise, unseal and configure Vault for SecureShip.
# Run after:  make vault-install
set -euo pipefail
cd "$(dirname "$0")"
NS=vault
# Namespaces allowed to read the app secret, comma-separated (e.g. secureship-dev,secureship-prod)
APP_NS=${APP_NS:-secureship-dev}
v() { kubectl -n $NS exec vault-0 -- "$@"; }

echo "Waiting for vault-0 to be created and running..."
for _ in $(seq 1 60); do kubectl -n $NS get pod vault-0 >/dev/null 2>&1 && break; sleep 3; done
kubectl -n $NS wait --for=jsonpath='{.status.phase}'=Running pod/vault-0 --timeout=180s

# `vault status` exits 2 when sealed, so capture its output instead of trusting the exit code.
STATUS=$(v vault status -format=json 2>/dev/null || true)
if echo "$STATUS" | grep -q '"initialized": false'; then
  if [ -s vault-init.json ]; then
    echo "ERROR: Vault reports uninitialised but vault-init.json exists. Not overwriting it." >&2
    exit 1
  fi
  echo "Initialising Vault (1 key share - lab only; use 5 key shares / threshold 3 + auto-unseal in real production)"
  umask 077
  v vault operator init -key-shares=1 -key-threshold=1 -format=json > vault-init.json.tmp
  mv vault-init.json.tmp vault-init.json
  echo "Saved unseal key + root token to vault/vault-init.json (git-ignored). Back it up!"
elif [ ! -s vault-init.json ]; then
  echo "ERROR: Vault is already initialised but vault/vault-init.json is missing." >&2
  exit 1
fi

UNSEAL_KEY=$(python3 -c 'import json;print(json.load(open("vault-init.json"))["unseal_keys_b64"][0])')
ROOT_TOKEN=$(python3 -c 'import json;print(json.load(open("vault-init.json"))["root_token"])')
v vault operator unseal "$UNSEAL_KEY" >/dev/null && echo "Vault unsealed."

vt() { kubectl -n $NS exec -i vault-0 -- env VAULT_TOKEN="$ROOT_TOKEN" vault "$@"; }

vt secrets enable -path=secret kv-v2 2>/dev/null || echo "kv-v2 already enabled"
# Create the app secret only once - re-running this script (e.g. to unseal) must not rotate it
# API_TOKEN = read+write, API_READ_TOKEN = read-only (see app/app.py for the scopes)
if vt kv get secret/secureship/app >/dev/null 2>&1; then
  echo "secret/secureship/app already exists - keeping it"
  # Older setups only had API_TOKEN: add the read-only token without touching the existing one
  if ! vt kv get -field=API_READ_TOKEN secret/secureship/app >/dev/null 2>&1; then
    vt kv patch secret/secureship/app API_READ_TOKEN="$(openssl rand -hex 24)" >/dev/null
    echo "added API_READ_TOKEN"
  fi
else
  vt kv put secret/secureship/app API_TOKEN="$(openssl rand -hex 24)" API_READ_TOKEN="$(openssl rand -hex 24)" >/dev/null
fi

vt auth enable kubernetes 2>/dev/null || echo "kubernetes auth already enabled"
vt write auth/kubernetes/config kubernetes_host="https://kubernetes.default.svc:443"

vt policy write secureship - < secureship-policy.hcl
vt write auth/kubernetes/role/secureship \
  bound_service_account_names=secureship \
  bound_service_account_namespaces="$APP_NS" \
  policies=secureship \
  ttl=1h

echo
echo "Done. Enable it the GitOps way: set 'vault: { enabled: true }' in helm/secureship/values-dev.yaml,"
echo "commit and push - Argo CD rolls it out. (Before Phase 6: helm upgrade ... --set vault.enabled=true)"
FIRST_NS=${APP_NS%%,*}
echo "Verify: kubectl -n $FIRST_NS exec deploy/secureship-dev -c app -- test -s /vault/secrets/app.env && echo OK"
echo "Rotate: vault kv patch secret/secureship/app API_TOKEN=<new> (or API_READ_TOKEN=<new>), then"
echo "        kubectl -n $FIRST_NS rollout restart deploy  (the agent renders the new value at start)"
