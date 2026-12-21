# Failure model

This is the written failure model required by the brief. It states exactly which
faults the system tolerates, which it does not, and what the guarantee is in each
case.

## System model

- 5 replica nodes (`node1`–`node5`) plus a stateless gateway and observability
  stack, deployed with `docker compose up --build`.
- Replicas: `node1`–`node3` in simulated `region-a` (netem egress 40 ms ± 10 ms),
  `node4`–`node5` in simulated `region-b` (70 ms ± 15 ms). Cross-region RTT is
  ≈ 110 ms ± 18 ms, inside the brief's 80–150 ms range.
- Every replica holds the full CRDT document and gossips all ops to all peers
  (full mesh, push every 250 ms and inline on edit).
- Clients talk to the gateway (`POST /edit`, `GET /doc`). Sessions are sticky to
  one replica by `X-Session-Id` (SHA-1 mod N); on failure the gateway fails over
  to the next replica.
- **No wall clock is used anywhere in the CRDT.** Ordering is by Lamport clock
  and replica id only, so clock skew, NTP steps, and a replica with a wrong clock
  cannot affect convergence. A wrong clock can only affect log timestamps.

## Faults tolerated

| Fault | Model | Behaviour | Evidence |
|---|---|---|---|
| Crash-stop of a replica | Node dies (`docker kill`), no restart for a while | Gateway fails over on timeout (`GATEWAY_TIMEOUT=5 s`); remaining replicas keep accepting edits; gossip marks the peer `error` and retries on the next tick | `tests/test_service.py` (kill + restart), campaign `node_kill` |
| Crash-recovery | Node restarts empty (`docker start`) | On start it asks peers for `/doc`, restores the most up-to-date `/state` snapshot, then peers detect the new instance id (`X-Instance-Id`) and resend their full logs; missed ops are re-applied idempotently | `tests/test_service.py` (kill, edit while down, restart, catch-up), campaign `node_kill` |
| Network partition / link loss | One node isolated from all peers (`docker network disconnect`) | Split brain is impossible for state: each side is a valid CRDT state. On heal, gossip reconnects and both sides merge to identical state | campaign `network_partition`, `tests/test_gc.py` (offline replica + GC blocking) |
| Packet loss | 30 % egress loss on one node | Gossip retries every 250 ms; lost HTTP requests are retried; client may see elevated latency but no divergence | campaign `packet_loss` |
| Latency spike | 400 ms egress delay on one node | Client latency rises on sessions routed there; other replicas unaffected; no errors expected unless gateway timeout is exceeded | campaign `latency_spike` |
| CPU pressure / slow node | 2 CPU-burner processes inside one replica | That replica slows; sticky sessions routed to it see higher p99; failover still possible if timeout exceeded | campaign `cpu_pressure` |
| Traffic spike | 20× steady load (200–600 edits/s, 80 concurrent) | Latency SLO may degrade; errors should stay bounded (no crashes); the closed-loop gateway retries other replicas | campaign `traffic_spike` |
| Process pause | `docker pause` on one node (gray failure: TCP accepted but no reply) | Gateway timeout triggers failover to the next replica; peers keep retrying gossip | campaign `node_pause` |
| Client retries / duplicate ops | Duplicate gossip and duplicate HTTP retry | Op ids are `(lamport, replica_id)`; `Replica.apply` is idempotent; re-applying an op is a no-op | property test, `tests/test_sequence.py` |
| Offline client for up to 7 days | Replica absent for days | Its `add_member` entry keeps its vector in every peer, so GC will not collect tombstones it has not acknowledged; on return it restores state and merges | `tests/test_gc.py::test_offline_member_blocks_gc_until_it_syncs` |
| Clock skew / wrong clock | ±500 ms or arbitrary wall-clock error on any replica | Zero effect: no wall clock is read by the CRDT | `tests/test_sequence.py` (hidden-viva scenario with wrong clock) |

## Faults NOT tolerated (explicit limitations)

- **Byzantine / malicious replicas**: no signatures or op authentication. A
  replica that sends forged ops or corrupt state can poison the document. Out of
  scope for the brief; mitigation would be per-replica signing of ops.
- **Permanent loss of all replicas holding unique ops**: ops exist only in the
  in-memory logs of replicas that have seen them; there is no WAL/fsync. A
  single replica crash loses only ops not yet gossiped (acknowledged edits are
  returned after local apply and inline push to peers, but the HTTP response does
  not wait for a quorum ack). See "Durability" below.
- **Disk corruption**: no checksums on the snapshot; zlib's Adler-32 detects
  corrupt compressed state and `from_state` raises, causing restore to try the
  next peer.
- **Gateway crash**: the gateway is stateless; it is restarted by compose
  (`restart: unless-stopped`), and clients retry. A gateway outage drops
  in-flight requests.
- **Replica joining after GC**: GC assumes the membership is known
  (`add_member` for all 5 replicas at startup). A brand-new replica that never
  existed in the vectors could miss tombstones already collected; joiners must
  sync state before GC or be registered first.
- **Large documents under inline fan-out**: each edit fans out to 4 peers inline
  and `/edit` returns the full document text and runs; latency grows with
  document size (O(doc) per edit). Designed for the brief's scale, not for MBs.

## Durability / acknowledgement semantics

- An edit is acknowledged (HTTP 200) after it is applied locally and pushed
  inline to all reachable peers; unreachable peers receive it on the next gossip
  tick after they return.
- If the accepting replica crashes **before** any peer receives the op, the
  client saw a 200 for an edit that is lost. This is a deliberate availability
  choice (no quorum wait) and is listed as a limitation; a quorum-ack mode would
  trade latency for RPO = 0.
- Eventual consistency guarantee: any set of ops that has reached at least one
  live replica is never lost and all live replicas converge to the same text,
  runs and version vectors.

## Membership and GC safety

- Each replica registers all 5 member ids in its version vectors at startup.
- A tombstone is collectable only when every member's vector covers the delete
  op's id, the local replica dominates every known member's version vector (so
  an in-flight insert that references the tombstone as its origin cannot be
  orphaned), and the tombstone is a leaf of the origin tree (leaf pruning). An
  offline member therefore blocks GC of tombstones it has not acknowledged; this
  is the storage-vs-coordination conflict from the brief, resolved in favour of
  convergence. The dominance condition was shown necessary by the TLA+ model
  (`spec/README.md`): removing it violates `GCSafe`.
- Undo of a delete restores the text by inserting a fresh node (and its active
  formatting) at the old origin instead of emitting `set_deleted FALSE`. This
  avoids resurrecting a tombstone that another replica may already have
  collected; the model checker found that race as a `Convergence` violation.
- GC is optional and idempotent; nodes run it on demand via `POST /gc`.
