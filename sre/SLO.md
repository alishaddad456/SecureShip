# SecureShip – SLIs, SLOs, SLA and Error Budget

## Definitions (interview-ready)
| Term | Meaning | SecureShip example |
|---|---|---|
| **SLI** – Service Level *Indicator* | A measured ratio of good events to total events | % of requests that return non-5xx |
| **SLO** – Service Level *Objective* | Internal target for an SLI over a window | 99.5 % availability over 30 days |
| **SLA** – Service Level *Agreement* | External, contractual promise with penalties; always looser than the SLO | 99.0 % monthly, service credits if missed |
| **Error budget** | `1 − SLO` – the unreliability you are *allowed* | 0.5 % of requests ≈ 3 h 36 m of full downtime / 30 days |

## SLIs and SLOs
| SLI | PromQL (good / total) | SLO (30 d) |
|---|---|---|
| Availability | `sum(rate(http_requests_total{status!~"5.."}[30d])) / sum(rate(http_requests_total[30d]))` | **99.5 %** |
| Latency | `sum(rate(http_request_duration_seconds_bucket{le="0.25"}[30d])) / sum(rate(http_request_duration_seconds_count[30d]))` | **95 %** of requests < 250 ms |

## Error-budget policy
| Budget remaining | Action |
|---|---|
| > 50 % | Ship features normally |
| 25 – 50 % | Extra review for risky changes; prioritise reliability tickets |
| < 25 % | Only bug fixes & reliability work; on-call reviews every deploy |
| Exhausted | **Feature freeze** until budget recovers; mandatory post-mortem |

## Alerting: multi-window, multi-burn-rate
Alert on how *fast* the budget is being consumed, not on raw error rate (see `slo-rules.yaml`):
* **Page** – burn rate 14.4× over 1 h *and* 5 m (2 % of budget gone in 1 h)
* **Ticket** – burn rate 6× over 6 h *and* 30 m (5 % of budget gone in 6 h)

## Reliability tests in this repo
| Test | How | What you prove |
|---|---|---|
| Load test | `k6 run sre/k6/load-test.js` | p95 < 250 ms, error rate < 0.5 % at target load; HPA scales out |
| Pod failure | `sre/chaos/pod-kill.sh` | PDB + replicas keep the service up; SLI does not drop |
| Node failure | `sre/chaos/node-drain.sh` | Workloads reschedule; topology spread works |
| Drift | `kubectl scale deploy/secureship --replicas=0 -n secureship-dev` | Argo CD self-heals within ~3 min |
| Disaster recovery | `sre/dr/DR.md` | Rebuild the cluster from Git with Argo CD; measure RTO |
