# Post-mortem: Cluster instability from memory exhaustion (blameless)
**Date:** 2026-12-05 · **Duration:** ~90 min · **Severity:** Medium (lab) · **Author:** Ali Shaddad

## Summary
While installing kube-prometheus-stack, Grafana and Alertmanager failed to start, core
monitoring pods entered CrashLoopBackOff, Grafana port-forwards kept dropping, and the
Kubernetes API briefly returned "Forbidden" to the cluster admin. Root cause: the Kali VM
(8 GB RAM) ran out of memory and swap while running kind, Argo CD, Jenkins, Prometheus and
image loading at the same time. Fixed by freeing memory and raising the VM to 10 GB.

## Impact
- Monitoring unavailable for ~90 min; Grafana unreachable intermittently
- API server restarted once (temporary RBAC "Forbidden" for ~2 min)
- No impact on the SecureShip application itself (it stayed Ready)

## Timeline
| Time | Event |
|---|---|
| 12:26 | `make monitoring-install` started; images pulling slowly |
| 12:31 | Grafana `ImagePullBackOff`: "connection reset by peer" on a large image |
| 12:40 | Images pre-pulled on host and loaded into kind nodes (heavy disk/memory use) |
| 13:06 | Operator and kube-state-metrics in CrashLoopBackOff; many restarts |
| 13:10 | `free -h`: swap 953Mi/953Mi used — memory exhaustion confirmed |
| 13:10 | Mitigation: stopped image loading and Jenkins; restarted crashing pods |
| 14:02 | API server restart → temporary "Forbidden" for admin |
| 14:10 | VM memory raised 8 GB → 10 GB; all pods Running; swap 0 |
| 14:20 | Grafana exposed via Traefik ingress instead of port-forward; dashboard live |

## Root cause
Insufficient memory for the combined workload on a single VM. Secondary: port-forward
to a Service breaks whenever the backing pod restarts.

## What went well
- Diagnosed with `kubectl get pods`, events, `free -h` instead of guessing
- GitOps app unaffected; Argo CD kept it in sync

## What went badly
- No resource budget planned before adding a large stack
- Port-forward used for a long-lived UI

## Action items
| Action | Type | Status |
|---|---|---|
| Raise VM memory to 10 GB | Mitigate | Done |
| Stop non-essential services (Jenkins) when not in use | Prevent | Done |
| Expose Grafana via ingress (grafana.local) | Prevent | Done |
| Set resource requests/limits for monitoring stack; check capacity before installs | Prevent | Open |
| Alert on node memory > 85% | Detect | Open |
