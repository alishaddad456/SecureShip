# Chaos experiment results (2026-12-05)

Load: k6 (`sre/k6/load-test.js`), 2 min. Fault: 4 pod kills, 20s apart (`sre/chaos/pod-kill.sh`).
Run with: `bash sre/chaos/experiment.sh A|B`

| Test | Replicas | Load | Pod kills | Error rate | p95 | SLO (<0.5% errors) |
|---|---|---|---|---|---|---|
| Baseline (dev) | 1 | 20 VUs | 0 | 0.00% (1/12414) | 106 ms | Pass |
| A (secureship) | 2 + PDB | 2 VUs | 4 | 0.28% (4/1404) | 8 ms | Pass |
| B (dev) | 1 | 20 VUs | 4 | 24.24% (3343/13791) | 25 ms | Fail |

## Findings
- 1 replica = single point of failure: ~29s total outage (~7s per pod kill) at ~114 req/s.
- 2 replicas + PodDisruptionBudget kept the error rate inside the SLO.
- Remaining errors in A were in-flight requests on the terminating pod.

## Action items
| Action | Status |
|---|---|
| Run at least 2 replicas + PDB in every environment that has an SLO | Open |
| Add a preStop sleep (5s) so endpoints are removed before the pod stops | Open |
| Note: Test A uses 2 VUs to stay under the Traefik rate limit (20 req/s → 429) | Info |
