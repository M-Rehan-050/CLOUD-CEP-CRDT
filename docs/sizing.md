# Back-of-envelope sizing vs measured

Numbers derived **before** coding the service layer, then compared with the
measured local run. Cluster numbers (with netem) are filled in from
`faults/results/campaign.json` after the Docker run; the comparison method is
the same.

## Workload assumptions (from the brief)

- 50 concurrent users on one document; 0.4 edits/s per active user →
  **λ_steady = 20 edits/s**.
- 20× spike within a minute → **λ_spike = 400 edits/s** offered.
- Each edit: gateway → 1 replica (`/edit`), replica applies locally and pushes
  inline to 4 peers (`/gossip`). So one edit ≈ 1 client request + 1 gateway
  forward + 4 gossip requests.
- Op payload ≈ 120 B JSON; edit request ≈ 60 B; edit response currently returns
  the full document text + runs (≈ 100 kB for a 100k-char doc).

## Little's law (L = λ W)

Steady state, target p50 ≈ 200 ms (cross-region) → per-request time in system
W ≈ 0.2 s. With λ = 20 edits/s:

- **L = 20 × 0.2 = 4 edits in flight** at steady state.
- During a 20× spike (λ = 400/s) with SLO p99 ≤ 1.5 s, W ≈ 0.4 s average →
  **L = 400 × 0.4 = 160 edits in flight** (≈ 3.2 per user if all 50 users
  type at 8 edits/s each — unrealistic; in practice the spike is concentrated
  in ~80 concurrent sessions, i.e. 5 edits/s per session, L ≈ 160).
- With 10 concurrent closed-loop load-generator sessions (local measurement):
  λ = 48.9 req/s, L = 10 → **W = L/λ = 0.204 s** mean latency, consistent with
  the observed p50 35 ms and heavy tail p99 389 ms.

## M/M/c estimate per replica

Model each replica's HTTP handler as c parallel servers. The edit path holds the
replica lock only for the local apply (~0.1 ms for 100k chars is optimistic;
`text()` is O(n), so ~5–10 ms) plus JSON serialisation of the response
(≈ 100 kB, ~1–3 ms). Assume mean service time 1/μ ≈ 15 ms per request
(conservative, including Python overhead), c = 8 worker threads per replica:

- Offered load per replica at steady state: λ_r = (20 client edits + 20 × 4
  gossip)/5 ≈ **20 req/s per replica** → a = λ_r/μ = 0.30 Erlangs, ρ = 0.037.
  Queueing wait ≈ 0 → W ≈ 15 ms + network.
- During a 20× spike: λ_r ≈ **400 req/s per replica** → a = 6.0 Erlangs,
  ρ = 0.75 with c = 8. Erlang-C wait is small but non-zero; plus GIL contention
  and 100 kB response serialisation, so the real p99 grows faster than M/M/c
  predicts.

## Measured vs estimate (local dev laptop, no netem)

| Quantity | Estimate | Measured | Gap explanation |
|---|---|---|---|
| Mean latency at λ ≈ 49 req/s, L = 10 | ≈ 15–40 ms (M/M/c, μ = 67/s) | **204 ms** (10 / 48.9) | Closed-loop generator: 10 sessions each wait for its own response, so L is fixed at 10 and latency absorbs all queueing. Inline fan-out to 4 peers runs inside the request path and waits for the slowest peer; Python GIL + per-replica lock serialises text()/JSON for 5-node fan-out; each request creates a new TCP connection (urllib). |
| Throughput at 10 sessions, 50/s offered | 50/s offered, should be met | 48.9/s | Target rate matched; latency is the pressure valve. |
| Error rate | 0 | 0 | No failures injected in this run. |
| p99 / p50 ratio | ~2–3× (M/M/c tail) | 11× (389 / 35 ms) | GIL scheduling and TCP connect/teardown create a long tail; ThreadingHTTPServer thread-per-request. |
| Storage, 100k live + 50k deleted chars | 6× raw pre-GC (node metadata) | 6.00× raw / 1.11× compressed pre-GC; **1.00× raw / 0.64× compressed after GC** | Run-length encoding + zlib; random text limits compression (honest workload). |
| 100k offline op merge | < 2 s target | 0.68 s (Python); Yjs 1.5 ms reference | Python pre-order tree walk + dict lookups; Yjs uses packed arrays and native JS. |

## Storage sizing for the 7-day offline case

- 50 users × 0.4 edits/s × 7 days = 12.1 M ops if **everyone** stayed offline;
  each op ≈ 120 B JSON ≈ **1.45 GB** of op-log to replay. Realistic single
  offline user: 0.4 × 604,800 = 242k ops ≈ 29 MB.
- Tombstones are not collected while an offline member has not acknowledged
  them (by design). With 50 % deletions and 100k live chars, the compact state
  pre-GC is 1.11× compressed; GC reduces it to 0.64×.
- Snapshot state is bounded by live text + anchors; the 3× metadata target is
  met with 4.7× headroom compressed (0.64× vs 3×).

## Conclusions / what to change at scale

1. Return deltas (ops + affected runs) from `/edit` instead of the full document
   to remove the O(doc) response cost.
2. Move gossip fan-out off the request path (fire-and-forget with bounded queue)
   so client latency is one local apply, not max(peer latency).
3. Shard documents across replica groups or use a faster runtime (Go/Rust) if
   200+ edits/s per document is required with p99 < 600 ms.
4. For the course scale (50 users, 20–400 edits/s offered, 100k chars) the
   single-process Python service meets the functional targets; the sizing shows
   latency, not correctness, is the first limit.
