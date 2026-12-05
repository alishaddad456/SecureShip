# Disaster Recovery

> **Executed drill (2026-12-05):** cluster deleted and rebuilt from Git with Argo CD - **RTO 42s**.
> The Velero steps below (PVs, runtime Secrets, Vault data) are the next step and have not been run yet.

## Backup & restore with Velero

**Targets:** RPO ≤ 1 h (hourly backups) · RTO ≤ 30 min (restore + verify)

GitOps already gives you most of the recovery: the *desired state* is in Git, so a brand-new
cluster plus Argo CD rebuilds every Deployment. Velero covers what Git does not: **persistent
volumes, Secrets created at runtime, and Vault's data**.

## 1. Install Velero (kind lab – MinIO as S3)
```bash
kubectl create ns velero
kubectl -n velero apply -f sre/dr/minio.yaml            # local S3-compatible store
cat > /tmp/creds <<EOF
[default]
aws_access_key_id=minio
aws_secret_access_key=minio12345
EOF
velero install --provider aws --plugins velero/velero-plugin-for-aws:v1.11.0 \
  --bucket velero --secret-file /tmp/creds --use-node-agent \
  --backup-location-config region=minio,s3ForcePathStyle=true,s3Url=http://minio.velero.svc:9000
```
On EKS use a real S3 bucket + IRSA instead of MinIO.

## 2. Schedule backups
```bash
velero schedule create secureship-hourly --schedule="0 * * * *" \
  --include-namespaces secureship,secureship-dev,vault --ttl 72h --default-volumes-to-fs-backup
```

## 3. DR drill (do this and record the timings – great interview story)
```bash
velero backup create drill-$(date +%s) --include-namespaces secureship-dev,vault --wait
date; kubectl delete ns secureship-dev            # the "disaster"
velero restore create --from-backup drill-XXXX --wait
kubectl -n secureship-dev get pods; date           # RTO = difference
curl -s http://secureship.local/readyz
```

## 4. Drill log
| Date | Scenario | Backup age (RPO) | Restore time (RTO) | Issues found | Fix |
|---|---|---|---|---|---|
| | Namespace deleted | | | | |
| | Vault pod + PVC lost | | | | |
