# Chaos experiment results (2026-12-05)

Load: k6 (`sre/k6/load-test.js`), 2 min. Fault: 4 pod kills, 20s apart (`sre/chaos/pod-kill.sh`).
Run with: `bash sre/chaos/experiment.sh A|B`

| Test | Replicas | Load | Pod kills | Error rate | p95 | SLO (<0.5% errors) |
|---|---|---|---|---|---|---|
| Baseline (dev) | 1 | 20 VUs | 0 | 0.00% (1/12414) | 106 ms | Pass |
| A (secureship) | 2 + PDB | 2 VUs | 4 | 0.28% (4/1404) | 8 ms | Pass |
| B (dev) | 1 | 20 VUs | 4 | 24.24% (3343/13791) | 25 ms | Fail |
| A + preStop 5s | 2 + PDB | 2 VUs | 4 | 0.19% (2/1002) | 186 ms (p99 1.22s) | Pass (errors) / Fail (p99) |

### Re-test with PostgreSQL and read/write tokens (2026-12-14)
The app now stores data in PostgreSQL, and every k6 iteration writes a shipment and reads it back by id.

| Test | Replicas | Load | Pod kills | Error rate | p95 | SLO (<0.5% errors) |
|---|---|---|---|---|---|---|
| Baseline (dev) | 1 | 20 VUs, 1 min | 0 | 0.00% (0/6268) | 172 ms (p99 237 ms) | Pass |
| A (secureship) | 2 + PDB + preStop | 2 VUs, 2 min | 4 | 0.00% (0/1780) | 16 ms (p99 31 ms) | Pass |

Throughput fell from ~114 to ~103 req/s and p95 rose from 106 to 172 ms: each request now does a real
database write/read instead of a Python dict lookup. Still inside the SLO (p95 < 250 ms).

## Findings
- 1 replica = single point of failure: ~29s total outage (~7s per pod kill) at ~114 req/s.
- 2 replicas + PodDisruptionBudget kept the error rate inside the SLO.
- Remaining errors in A were in-flight requests on the terminating pod.

## Action items
| Action | Status |
|---|---|
| Run at least 2 replicas + PDB in every environment that has an SLO | Open |
| Add a preStop sleep (5s) so endpoints are removed before the pod stops | Done |
| Note: Test A uses 2 VUs to stay under the Traefik rate limit (20 req/s → 429) | Info |
| Fix pod-kill.sh: it picked a pod that was already Terminating | Done |
| Investigate slow shutdown: a pod stayed Terminating >30s and p99 hit 1.22s (gunicorn graceful timeout?) | Not seen in the 2026-12-14 re-test (p99 31 ms); keep watching |
