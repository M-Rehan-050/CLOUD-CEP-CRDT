# SLOs and error budget

Derived from the brief's scenario (50 users, some offline up to 7 days, cross-region
RTT 80–150 ms, traffic spikes up to 20× within a minute) and the numeric targets
(merge 100k offline ops < 2 s, post-GC metadata < 3× doc size).

## Service level indicators and objectives

Measured at the gateway for `POST /edit` (the interactive path; `GET /doc` is
held to the same latency objective). Fault windows are excluded from the normal
SLO and reported separately in the campaign.

| SLI | SLO (normal operation) | SLO (during a single-node fault / 20× spike) | Rationale |
|---|---|---|---|
| Latency p50 | ≤ 200 ms | ≤ 400 ms | One cross-region RTT (~110 ms) + inline fan-out to the slowest peer (~70 ms) + local processing |
| Latency p99 | ≤ 600 ms | ≤ 1500 ms | Absorbs netem tail (40–70 ms ± 10–15 ms), Python scheduling, and a retry after one failed peer |
| Latency p99.9 | ≤ 1500 ms | ≤ 3000 ms | Gateway failover path: one request timeout (capped at 5 s) or one retry; target keeps interactive editing usable |
| Throughput | ≥ 20 edits/s sustained with p99 ≤ 600 ms | ≥ 200 edits/s (20× spike) with error rate ≤ 2 % | 50 users × 0.4 edits/s steady = 20/s; 20× = 400/s offered, half absorbed by load shedding/timeouts |
| Availability | 99.5 % of requests succeed (non-5xx) over 30 days | ≥ 98 % during a single-node fault | 5 replicas + stateless gateway; any single replica can fail |
| Durability | 0 acknowledged edits lost if at least one peer received the op | Same | No quorum ack (see failure model); acknowledged edit is pushed inline to all reachable peers before returning |
| Convergence | All live replicas identical (text, runs, vectors) within 2 s after the last op is delivered | Within 5 s after fault recovery | Gossip every 250 ms + inline push on edit; catch-up on restart |
| Merge benchmark | 100k offline ops merge < 2 s | n/a | Brief target; measured 0.68 s (Python) |
| Metadata after GC | < 3× document size | n/a | Brief target; measured 0.64× compressed / 1.00× raw |

## Error budget (30-day month = 43,200 minutes)

| Objective | Budget | In minutes (availability view) |
|---|---|---|
| 99.5 % availability | 0.5 % of requests | 216 min/month (3.6 h) of full unavailability-equivalent |
| p99 ≤ 600 ms | ≤ 1 % of requests slower than 600 ms in any 30-day window | 432 min-equivalent at 1 % slow |
| p99.9 ≤ 1500 ms | ≤ 0.1 % of requests slower than 1500 ms | 43.2 min-equivalent |
| Error rate (non-5xx) ≤ 0.5 % | 0.5 % of requests | 216 min-equivalent |
| Convergence ≤ 2 s | ≤ 0.1 % of edits taking > 2 s to reach all live replicas | 43.2 min-equivalent |

Policy: during normal operation a single-node fault is an expected event and is
charged to the "during fault" SLOs, not the normal budget. Two or more
simultaneous replica failures, or gateway outage, consume the normal budget.
Exhausting 50 % of the monthly budget in a week freezes feature work and moves
to reliability fixes (error-budget policy).

## Measured evidence

- **Local dev (no netem), 5 replicas + gateway, 50 edits/s offered, 10 concurrent
  sessions, 10 s**: 490 requests, 0 errors, p50 35 ms, p99 389 ms, p99.9 804 ms
  (closed-loop load generator; see `scripts/local_cluster.py` and
  `faults/loadgen.py`). This is a single laptop and is not the cluster result.
- **Cluster with netem, fault campaign**: run `python faults/campaign.py --runs 5`
  after `docker compose up --build -d`; results are written to
  `faults/results/campaign.json` with per-fault p50/p99/p99.9, error rate,
  throughput and 95 % confidence intervals (Student-t, n = 5).
  **Status: pending the Docker run on a machine with Docker Desktop; numbers
  above the fold in the README/report must be replaced with the recorded JSON.**

## What would violate the SLOs (from the failure model)

- Gateway timeout (5 s) exceeded during a pause/failover → p99.9 breach.
- Full-document response on every edit at large document sizes → throughput
  collapse (O(doc) per edit).
- Python GIL / lock contention under 80 concurrent spike sessions → p99 breach.
- Replica restart catch-up when all peers are unavailable → availability breach
  until one peer returns.
