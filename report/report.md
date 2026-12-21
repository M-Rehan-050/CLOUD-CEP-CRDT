# Design, Build, Break and Prove: A From-Scratch Sequence CRDT for Offline Collaborative Editing

**Team:** M-Rehan-050, alihamza736, MSherDilKhan
**Course:** CE-439 Cloud and Distributed Computing, Fall 2025
**Topic 5:** Sequence CRDT for offline collaborative editing with rich text and undo

## Abstract

We design, implement, break and verify a Google-Docs-style collaborative editor for up to 50 concurrent users, including users who stay offline for up to seven days. The core replicated data type is an RGA-style sequence CRDT built from scratch in Python: every character has a Lamport-clock id and an origin pointer, formatting is a last-writer-wins register per character and attribute, and undo is per user. Replicas gossip operations and version vectors over a five-node deployment across two simulated regions with 80-150 ms round-trip latency, behind a stateless sticky-session gateway. Tombstones are collected with version-vector causal stability, a local-dominance condition and leaf pruning, while offline members block collection. We evaluate the system with a 10,000-case Hypothesis convergence suite, a hidden-viva scenario with a wrong system clock, a PlusCal/TLA+ model checked by TLC (3.19 million states generated, 0 errors), micro-benchmarks (100,000 offline ops merged in 0.68 s; metadata after GC 0.64x compressed document size; Yjs reference 1.5 ms), a local five-node load test and a seven-fault injection campaign harness with percentile and confidence-interval reporting. The formal model found two real garbage-collection safety bugs that we fixed in the implementation. The whole environment runs locally at USD 0, with a cloud-equivalent cost of USD 0.20-0.81 per million requests.

**Index Terms**---CRDT, RGA, collaborative editing, garbage collection, TLA+, fault injection, cloud distributed systems.

## I. Introduction

Collaborative text editors must let many users edit one document concurrently, including users who disconnect for days and then reconnect with a long queue of offline edits. The CAP/PACELC trade-off is resolved in favour of availability and partition tolerance: every replica accepts edits while disconnected, and convergence is restored when replicas exchange operations. The course brief fixes four numeric goals: all replicas converge to identical state after any merge order; 100,000 offline operations merge in under 2 s; metadata overhead stays under 3x document size after garbage collection; and three replicas that edit the same word offline, one with a wrong system clock, converge when they sync in a random order.

The central design conflict is tombstone garbage collection. Deletions must leave tombstones so that concurrent inserts keep a valid anchor, but keeping tombstones forever violates the storage target. Collecting them requires coordination, and a user who is offline for seven days blocks that coordination. A second conflict is availability versus durability: waiting for a quorum before acknowledging an edit would make latency and availability worse, while acknowledging locally can lose an edit if the accepting replica crashes before any peer receives it.

This report makes the following contributions:

1. A from-scratch RGA sequence CRDT with Lamport-only ordering, LWW rich-text marks and per-user undo, with no Yjs/Automerge code in the implementation.
2. A tombstone GC algorithm with causal stability, local dominance and leaf pruning, plus a compact binary state codec. The dominance condition and an undo/GC race were both discovered by model checking and fixed in the implementation.
3. A five-replica, two-region service with a sticky-session gateway, gossip, restart catch-up, Prometheus metrics, structured JSON logs and OpenTelemetry traces, deployed with one `docker compose up --build -d` command.
4. Correctness evidence from a 10,000-case property-based convergence suite, a hidden-viva clock-skew scenario, a TLC-checked TLA+/PlusCal model, and a counterexample run showing the GC dominance condition is necessary.
5. Benchmarks against the brief's targets and a Yjs reference, a sizing model compared with measurements, and a fault-injection campaign harness covering seven fault types with five runs each, percentiles and 95% confidence intervals.

The remainder of the report is organized as follows. Section II derives requirements and SLOs. Section III states the failure model. Section IV describes the design and trade-offs. Section V compares back-of-envelope sizing with measurements. Section VI presents correctness evidence. Section VII reports benchmarks. Section VIII describes the fault campaign. Sections IX-XII cover observability, cost, ethics and AI-assistant use. Section XIII discusses threats to validity, Section XIV lists limitations and future work, and Section XV concludes.

## II. Requirements, Stakeholders and SLOs

### A. Stakeholders and conflicting goals

| Stakeholder | Priority | What they need |
|---|---|---|
| End user (editor) | Low latency, never loses text | Edits acknowledged quickly, offline editing works, undo restores only the user's own actions |
| Operator | Availability and operability | One-command deploy, health checks, metrics, logs, traces, bounded storage |
| Finance / budget owner | Low cost | Whole test environment under USD 40, predictable cost per million requests |
| Regulator / compliance | Privacy and accountability | No hidden collection of document content, declared AI use, clear retention and failure impact |
| Course examiner | Evidence | Numeric targets, failure model, correctness proof, fault campaign, hidden-fault defence |

The conflicts are explicit. Strong consistency and durable acknowledgement conflict with low latency and availability. Aggressive GC reduces storage but conflicts with offline users and in-flight operations. A full-mesh gossip protocol is simple and converges quickly but costs bandwidth and CPU. The project chooses strong eventual consistency, local acknowledgement and full-mesh gossip for five replicas, and documents the resulting durability limit.

### B. Service level indicators and objectives

The workload is 50 users with an average of 0.4 edits/s per active user, i.e. 20 edits/s steady state, and a 20x spike to 400 edits/s offered. The brief's cross-region RTT is 80-150 ms. Table I lists the SLOs.

**TABLE I. SLOs (NORMAL OPERATION AND SINGLE-NODE FAULT / 20x SPIKE)**

| SLI | Normal SLO | Fault / spike SLO | Rationale |
|---|---|---|---|
| Latency p50 | <= 200 ms | <= 400 ms | One cross-region RTT (~110 ms) + inline fan-out to slowest peer + local processing |
| Latency p99 | <= 600 ms | <= 1500 ms | Netem tail, Python scheduling, one retry |
| Latency p99.9 | <= 1500 ms | <= 3000 ms | Gateway failover or retry path |
| Throughput | >= 20 edits/s sustained | >= 200 edits/s with error rate <= 2% | 50 users x 0.4 edits/s; 20x spike |
| Availability | 99.5% non-5xx over 30 days | >= 98% during single-node fault | Five replicas + stateless gateway |
| Durability | 0 acknowledged edits lost if >= 1 peer received the op | Same | No quorum acknowledgement |
| Convergence | All live replicas identical within 2 s after last delivery | Within 5 s after recovery | 250 ms gossip + inline push + restart catch-up |
| Merge benchmark | 100k offline ops < 2 s | n/a | Brief target; measured 0.68 s |
| Metadata after GC | < 3x document size | n/a | Brief target; measured 0.64x compressed / 1.00x raw |

### C. Error budget

A 30-day month has 43,200 minutes. At 99.5% availability the monthly error budget is 216 minutes (3.6 hours) of unavailability-equivalent. The latency budgets are 432 minutes-equivalent for p99 > 600 ms (1% of requests slow) and 43.2 minutes-equivalent for p99.9 > 1500 ms (0.1% slow). Convergence > 2 s is budgeted at 0.1% of edits (43.2 minutes-equivalent), and non-5xx errors at 0.5% (216 minutes-equivalent). A single-node fault during the campaign is charged to the "during fault" SLOs; two or more simultaneous replica failures or a gateway outage consume the normal budget. Exhausting 50% of the monthly budget in one week freezes feature work and triggers reliability fixes.

## III. Failure Model

Table II states exactly which faults are tolerated and which are outside the model. The model is crash-recovery with omissions, partitions, clock skew and gray failures; it is not Byzantine.

**TABLE II. FAILURE MODEL**

| Fault | Model | System behaviour | Evidence |
|---|---|---|---|
| Crash-stop | Node dies | Gateway fails over after timeout; remaining replicas accept edits; gossip retries | Service test (kill + restart), campaign `node_kill` |
| Crash-recovery | Node restarts empty | Restores most up-to-date `/state` from a peer, then peers detect new `X-Instance-Id` and resend logs; idempotent apply | Service test, campaign `node_kill` |
| Network partition | One node isolated | Both sides remain valid CRDT states; gossip reconnects and merges after heal | Campaign `network_partition`; offline-member GC test |
| Packet loss | 30% egress loss on one node | Gossip retries every 250 ms; client retries; no divergence | Campaign `packet_loss` |
| Latency spike | 400 ms egress delay | Latency rises on sessions routed there; other replicas unaffected | Campaign `latency_spike` |
| CPU pressure | CPU burners in one replica | Slower responses on that replica; failover if timeout exceeded | Campaign `cpu_pressure` |
| Traffic spike | 20x offered load | Latency SLO may degrade; errors stay bounded; no crash | Campaign `traffic_spike` |
| Process pause (gray failure) | Paused node accepts TCP but never replies | Gateway timeout triggers failover; peers keep retrying | Campaign `node_pause` |
| Duplicate ops / retries | Duplicate HTTP and gossip delivery | Op ids are unique; apply is idempotent | Property test, service test |
| Offline member (7 days) | Member absent | Registered member vector blocks GC of tombstones it has not acknowledged; on return it restores and merges | `test_offline_member_blocks_gc_until_it_syncs` |
| Clock skew / wrong clock | Arbitrary wall-clock error | No effect: the CRDT never reads wall clock | Hidden-viva scenario test |

Faults not tolerated: Byzantine or malicious replicas (no signatures or authentication); permanent loss of all replicas that hold unique operations (no WAL/fsync, and HTTP 200 does not wait for a quorum); disk corruption beyond zlib's error detection; gateway crash dropping in-flight requests; a brand-new replica that joins after GC without being registered; and very large documents under inline full-mesh fan-out because each edit returns the full document and waits for peers.

Durability semantics are deliberately available-first. An edit is acknowledged after local apply and inline push to all reachable peers. If the accepting replica crashes before any peer receives the op, the client saw 200 for an edit that is lost. Any operation that reaches at least one live replica is never lost and all live replicas converge. A quorum-ack mode would trade latency and availability for RPO = 0 and is listed as future work.

## IV. System Design and Trade-offs

### A. RGA sequence CRDT

Each character is a node with a globally unique id `(lamport, replica_id)` and an `origin` equal to the visible character to its left when it was typed (or `HEAD` for the start of the document). Document order is a pre-order walk of the origin tree with siblings sorted by descending id. The tree depends only on the set of applied operations, not on delivery order, so replicas that have seen the same operations render identical text. Lamport clocks advance on local operations and on delivery (`clock = max(clock, op.lamport)`), and a tie is broken by replica id; wall clocks are never used. This makes clock skew and wrong system clocks irrelevant to convergence.

Insert is idempotent by id. An insert whose origin is missing waits in a pending list and is re-applied when its origin arrives. A delete emits a `set_deleted` operation with a target id and a Boolean value; each node stores an LWW `(value, delete_timestamp)` pair keyed by op id. Formatting is an LWW register per `(character, attribute)` (bold, italic), so concurrent marks converge. The rendered view is a list of runs `(text, active_attributes)`.

Undo is per replica. Each user's local actions push entries on that replica's own stack; undo pops only the local user's latest action and emits new operations that gossip normally. Undoing an insert emits `set_deleted TRUE` on that node. Undoing a format emits a `format` op restoring the previous value. Undoing a delete inserts a fresh node with the deleted character and its active formatting at the original origin. The fresh-insert choice is deliberate: model checking showed that "undelete" via `set_deleted FALSE` races with tombstone GC, because another replica may already have collected the old tombstone before the undelete arrives.

**ALGORITHM 1. Core apply, pending drain and GC safety conditions (implementation sketch).**

```
apply(op):                         # idempotent, out-of-order safe
  if op.id in seen: return
  log.append(op); observe(op.id)
  if _apply(op): drain()           # apply pending ops whose origin/target arrived
  else: pending.append(op)         # wait for missing origin/target

_apply(insert):                    # RGA node
  if origin is not None and origin not in nodes: return False
  nodes[id] = Node(id, origin, char); return True
_apply(set_deleted):               # LWW by op id
  n = nodes.get(target); if n is None: return False
  if n.deleted_ts is None or id > n.deleted_ts:
      n.deleted, n.deleted_ts = value, id
  return True

gc():                              # leaf pruning of safe tombstones
  stable = {id | node.deleted
                 and all(vectors[m][del_ts.replica] >= del_ts.lamport for m)
                 and all(seen.get(r,0) >= lam for vec in vectors.values()
                                              for r,lam in vec.items())}
  remove stable leaves, then repeat for parents that become leaves
```

### B. Tombstone GC, offline members and state codec

Deleting a character marks it deleted but keeps it as a tombstone so concurrent inserts can still use it as an origin. `Replica.gc()` removes tombstones only when all three conditions hold: (1) every known member's version vector covers the delete op's id (causal stability); (2) the local replica's `seen` vector dominates every known member's version vector, so the local replica has received every op any member is known to have seen; and (3) the tombstone is a leaf of the origin tree, so no surviving node references it as origin. After removing a leaf, its origin may become a leaf and is pruned in turn.

Condition (2) is the local-dominance condition. Without it, a replica could collect a tombstone while a peer's insert referencing that tombstone as origin is still in flight; the insert would then wait forever for a missing origin. This was a real bug found by the TLA+ model and reproduced in Python; the fix and regression test are described in Section VI. Condition (1) means a member offline for seven days blocks GC of tombstones it has not acknowledged, which is the storage-versus-coordination conflict from the brief resolved in favour of convergence. `add_member()` registers all expected members at startup; a member that never existed in the vectors is outside the membership assumption.

`export_state()` writes a compact binary snapshot: varint deltas, a replica id table, origin back-distances, run-length encoding for sequential typing and optional zlib compression. On the 100k-op benchmark, pre-GC state is 6.00x raw / 1.11x compressed document size; after collecting 50k tombstones it is 1.00x raw / 0.64x compressed, below the 3x target with 4.7x headroom compressed.

### C. Service architecture and one-command deployment

[[FIGURE:architecture]]

The deployment is defined in `docker-compose.yml` and starts with one command: `docker compose up --build -d`. It contains five replica containers, a stateless gateway, Prometheus and Jaeger. `node1`-`node3` are in simulated `region-a` with `tc netem` egress delay 40 ms +/- 10 ms; `node4`-`node5` are in `region-b` with 70 ms +/- 15 ms. Cross-region RTT is therefore about 110 ms +/- 18 ms, inside the required 80-150 ms. The entrypoint applies netem per node and falls back with a warning if `NET_ADMIN` is unavailable.

Each replica holds the full CRDT document and gossips operations and version vectors to all peers every 250 ms and inline on each edit. The gateway exposes `POST /edit` and `GET /doc`. It routes a session to a replica by `X-Session-Id` hashed modulo the replica count, so a user's sequential edits reach the same replica and see their own prefix, while a failure triggers failover to the next replica with a timeout. Replicas expose `/doc`, `/state`, `/gossip`, `/gc`, `/metrics` and `/healthz`. On restart a replica asks peers for `/doc`, restores the most up-to-date `/state`, and peers detect the new `X-Instance-Id` and resend their logs.

A local runner (`scripts/local_cluster.py`) starts the same five replicas and gateway on ports 18001-18005 and 18080 without Docker, which is how the integration tests and local load measurements were run on the development laptop.

### D. Observability

Every node exposes Prometheus metrics at `GET /metrics` (request counts and latencies, gossip results, CRDT op counts, GC counts, document size). Services emit structured JSON logs with request id, session id, route, status and latency. The gateway injects W3C trace context; gateway and replica spans are exported over OTLP/HTTP to Jaeger, so one edit produces a trace spanning the gateway and replicas. The integration test asserts that at least one trace crosses three or more services, and `faults/find_trace.py` extracts a trace that crosses three or more services during a failure from Jaeger.

### E. Trade-off analysis

**TABLE III. DESIGN TRADE-OFFS**

| Decision | Alternative | Why chosen | Cost / limitation |
|---|---|---|---|
| RGA origin tree with descending ids | Logoot/YATA/Fugue | Simple, well-understood, no interleaving anomalies for our sibling order; fits Python | Per-character metadata; 0.68 s for 100k ops vs 1.5 ms for Yjs |
| Lamport clocks only | Wall-clock timestamps | Immune to wrong clocks and skew; deterministic tie-break by replica id | Ids grow with causal history; no real-time ordering |
| LWW deleted flag | Grow-only delete set | Concurrent deletes converge; enables explicit undo semantics | Needs timestamp per tombstone |
| Undo of delete reinserts fresh node | `set_deleted FALSE` undelete | Safe after GC; no resurrection of collected tombstones | Old tombstone remains until GC; formatting copied as new marks |
| GC: causal stability + dominance + leaf pruning | No GC; coordinated GC | Meets < 3x metadata target; keeps convergence under in-flight inserts and offline members | Offline member blocks GC; requires registered membership |
| Full-mesh gossip, inline push | Quorum replication; partial mesh | Simple, low tail latency for 5 replicas; converges quickly | O(n^2) messages; request latency includes slowest peer |
| Sticky gateway routing | Round-robin | Sequential edits from one user see their prefix; avoids stale read surprises | Failover needed on node failure; session affinity can imbalance load |
| Local acknowledgement | Quorum acknowledgement | Available and fast under partitions | Acknowledged edit can be lost if the accepting replica dies before any peer receives it |
| Python implementation | Go/Rust | Fast development, readable code, sufficient for course scale | GIL and per-node lock limit throughput; 0.68 s merge vs 1.5 ms Yjs |

### F. Related work

RGA [1] introduced the replicated growable array with unique insertion ids and an origin tree; our sequence type follows that model and adds a deterministic descending `(lamport, replica_id)` sibling order. Shapiro et al. [2], [3] formalized CRDTs, strong eventual consistency and causal stability, which underpin our tombstone GC and convergence argument. Lamport clocks [4] provide the only ordering mechanism in the implementation; no wall clock is read. Kleppmann and Beresford [5] describe LWW registers in a CRDT JSON datatype, the same register semantics we use for per-character formatting and deleted flags, and Kleppmann [6] analyses interleaving anomalies that motivate careful sibling ordering. Yjs [7] is a production CRDT framework; we use it only as a reference benchmark and do not import it into the implementation.

For sizing we use Little's law [8] and the Erlang-C/M/M/c model [9]. For correctness evidence the brief permits TLA+/PlusCal with TLC, a Jepsen/Porcupine-style linearizability checker, or a property-based suite with at least 10,000 cases; we use all three ideas in spirit: a 10,000-case Hypothesis suite as the primary evidence, a PlusCal/TLA+ model checked with TLC, and a discussion of why linearizability is not the right property for an eventually consistent CRDT [10]. Prometheus, OpenTelemetry and Jaeger [11] provide the observability stack, and `tc netem` [12] provides the simulated region latency. Cloud pricing for the cost-equivalent estimate uses AWS EC2 on-demand list prices [13]. Practical discussions of tombstone GC in CRDT systems [11] informed the decision to make offline membership block collection.

## V. Back-of-Envelope Sizing vs Measured

### A. Workload and Little's law

At steady state, 50 users x 0.4 edits/s = 20 edits/s. With target p50 <= 200 ms, per-request time in system W <= 0.2 s, so Little's law gives L = lambda W = 20 x 0.2 = 4 edits in flight. At a 20x spike (400 edits/s) with average W <= 0.4 s, L = 160 edits in flight. Each edit is one client request, one gateway forward, and four inline gossip requests, so one edit creates about five HTTP requests across the cluster.

### B. M/M/c estimate per replica

Model each replica as c = 8 worker threads with mean service time 1/mu = 15 ms (conservative, including Python overhead and serialization). At steady state the offered load per replica is (20 client edits + 80 gossip requests)/5 = 20 req/s, so a = lambda/mu = 0.30 Erlangs and utilization rho = 0.037; queueing wait is approximately zero and W is about 15 ms plus network. At 20x spike, 400 req/s per replica gives a = 6.0 Erlangs, rho = 0.75 with c = 8; Erlang-C wait is small but non-zero, and GIL contention and 100 kB response serialization make the real tail grow faster than M/M/c predicts.

### C. Measured vs estimate

**TABLE IV. SIZING ESTIMATE VS LOCAL MEASUREMENT (NO NETEM, DEV LAPTOP)**

| Quantity | Estimate | Measured | Gap explanation |
|---|---|---|---|
| Mean latency at ~49 req/s, L = 10 | ~15-40 ms | 204 ms (10 / 48.9) | Closed-loop generator holds L = 10; inline fan-out waits for slowest peer; GIL/lock; new TCP connection per request |
| Throughput at 50/s offered | 50/s | 48.9/s | Rate matched; latency is the pressure valve |
| Error rate | 0 | 0 | No faults injected |
| p99 / p50 | 2-3x | 11x (389 / 35 ms) | GIL scheduling, thread-per-request, TCP connect/teardown |
| 100k offline op merge | < 2 s | 0.68 s | Python pre-order tree walk; Yjs reference 1.5 ms |
| Storage, 100k live + 50k deleted chars | 6x raw pre-GC | 6.00x raw / 1.11x compressed pre-GC; 1.00x raw / 0.64x compressed post-GC | RLE + zlib on random text |

The local load run (five replicas + gateway, no netem, 50 edits/s offered, 10 concurrent sessions, 10 s) recorded 490 requests, 0 errors, p50 35.3 ms, p99 389 ms and p99.9 804 ms. The closed-loop generator fixes the number of in-flight requests, so queueing appears as latency rather than lost throughput. The M/M/c model underestimates tail latency because it assumes independent exponential service and no GIL, no inline peer fan-out and no connection setup. The model is still useful: it predicted the steady-state load per replica is low, and the measured mean latency (204 ms) is dominated by client-observed RTT and fan-out rather than server queueing. With the Docker cluster, cross-region netem adds about one RTT (~110 ms) to the gateway-to-replica and gossip paths; those measurements are recorded by the fault campaign.

### D. Storage sizing for the seven-day offline case

If all 50 users stayed offline for seven days, 50 x 0.4 edits/s x 604,800 s = 12.1 million ops; at about 120 B JSON per op this is 1.45 GB of op log. A realistic single offline user produces 0.4 x 604,800 = 242k ops, about 29 MB. Tombstones are not collected while an offline member has not acknowledged them, by design. Snapshot state is bounded by live text plus anchors; the 3x metadata target is met with 4.7x headroom compressed. At larger scale the report recommends returning deltas instead of the full document, moving gossip off the request path, and sharding documents or using a faster runtime.

## VI. Correctness Evidence

### A. Property-based convergence

`tests/test_sequence.py` generates random concurrent histories with Hypothesis: multiple replicas perform inserts, deletes, formatting and undo, exchange partial states in random order, and are checked for identical snapshots (ordered nodes, text, runs, node metadata). The suite runs 10,000 generated cases (about 80 s on the dev laptop). `tests/test_gc.py` adds a 300-case property test that combines random operations, random partial syncs, GC and state export/import round-trips, checking that all replicas still converge and snapshots round-trip identically.

The hidden-viva scenario is an explicit test: three replicas edit the same word offline, one is given a wrong system clock, and all six sync orders are checked. Because no component reads the wall clock, the result is identical in every order. Duplicate delivery is covered by re-applying operations and by the idempotent apply logic.

### B. TLA+/PlusCal model checked with TLC

`spec/CRDT.tla` models the core replica state machine in PlusCal and is translated to TLA+ for TLC. It models insert and set_deleted generation with Lamport ids, arbitrary-order delivery from a shared operation pool, pending operations that wait for a missing origin/target and drain when possible, RGA tree ordering, LWW delete updates, and GC. Four invariants are checked:

- `TypeOK`: logs, pending sets and node maps are well-formed.
- `GCSafe`: no pending insert references an already-collected tombstone.
- `Convergence`: replicas with the same log render the same text.
- `QuiescentConverged`: once every replica has every operation, nothing is pending and all replicas render the same text.

```
GCAllowed(r, id) ==
  /\ nodes[r][id].deleted
  /\ nodes[r][id].delTs /= NONE
  /\ DeleteSeenByAll(nodes[r][id].delTs)
  /\ LocalDominates(r)              \* the condition TLC showed is necessary
  /\ Leaf(r, id)

LocalDominates(r) == \A m \in Replicas : log[m] \subseteq log[r]
Collected(r, id) == id \notin DOMAIN nodes[r]
  /\ \E op \in log[r] \ pending[r] : op.kind = "insert" /\ op.id = id
GCSafe == \A r \in Replicas : \A op \in pending[r] :
  op.kind = "insert" => (op.origin = HEAD \/ ~Collected(r, op.origin))
```

With `Replicas = {1,2}`, `MaxOps = 2` and `Chars = {"a","b"}`, TLC reports no error: 3,192,041 states generated, 1,660,325 distinct states, depth 27, in 78-79 s on Java 21 with four workers. TLC's fingerprint collision estimates for that run were about 1.4e-7 optimistic and 1.5e-5 actual.

The model earned its keep by finding two real bugs. First, the original `stable(ts)` only checked that every member's vector covered the delete, not that the local replica had seen every operation members knew about. A counterexample: replica r2 inserts "c" after "b"; r1 deletes "b"; r2 sees the delete; r3 receives the delete and the vectors but not r2's insert. Without local dominance, r3 collects "b" and then can never apply r2's insert. Removing `LocalDominates` from `GCAllowed` and checking a bounded configuration (`MaxOps = 3`, `Chars = {"a"}`, `Cardinality(ops) <= 4`) makes TLC violate `GCSafe` in about 2 s (133,604 states generated, 63,401 distinct). The implementation now requires local dominance in `stable()` and has the regression test `test_gc_waits_for_in_flight_insert_referencing_tombstone`.

Second, an earlier version of the model allowed `set_deleted FALSE` (undelete) and TLC found a `Convergence` violation: one replica can collect a tombstone while another replica's undo later emits a resurrection operation targeting the collected id; the collector can never apply it and the two texts diverge. We changed undo of a delete to insert a fresh node with the old character and active formatting at the old origin, so no operation ever targets a collected tombstone. The regression test `test_undo_delete_after_peer_gc_converges` covers the race: one replica GCs the tombstone, the deleter undoes, both converge to "ab", and after syncing vectors the old tombstone is collected everywhere.

**TABLE VI. BUGS FOUND BY THE TLA+ MODEL AND FIXES**

| Bug | Counterexample | Root cause | Fix and regression test |
|---|---|---|---|
| GC orphans in-flight insert | r2 inserts after "b", r1 deletes "b", r3 collects "b" before r2's insert arrives | `stable()` checked members saw the delete but not that local `seen` dominates known vectors | Add local-dominance check in `stable()`; `test_gc_waits_for_in_flight_insert_referencing_tombstone` |
| Undelete races with GC | One replica collects tombstone; another replica's undo emits `set_deleted FALSE` for the collected id | Undo of delete resurrected the old node by id | Undo of delete inserts a fresh node at old origin with active formats; `test_undo_delete_after_peer_gc_converges` |

Model scope: membership is fixed at startup, formatting and undo stacks are not separate variables, and the model checks safety/convergence rather than GC liveness. Undo of an insert or format emits operations on live nodes (the monotonic case modelled), and undo of a delete is a fresh insert (also modelled). The bounded model check complements, rather than replaces, the standard RGA tree-order argument and the 10,000-case property test.

## VII. Implementation and Benchmarks

The implementation is pure Python for the CRDT (`crdt/sequence.py`, `crdt/codec.py`) with no external CRDT dependencies; Yjs 13.6.33 appears only in `benchmarks/reference/` as a reference. The service (`service/app.py`) uses only the Python standard library for HTTP plus `prometheus-client` and OpenTelemetry packages for observability.

**TABLE V. BENCHMARKS**

| Benchmark | Target | Measured | Notes |
|---|---|---|---|
| Merge 100,000 offline ops | < 2 s | ~0.68 s | Python RGA merge on dev laptop |
| Yjs reference merge 100,000 ops | Reference only | ~1.5 ms | Yjs 13.6.33, Node 24; not used in implementation |
| Metadata after GC, 100k live + 50k tombstones | < 3x doc size | 0.64x compressed / 1.00x raw | Before GC: 1.11x compressed / 6.00x raw; 50k tombstones collected |
| 10,000-case Hypothesis convergence | Pass | 25 tests pass in 101.7 s (full suite) | Includes 10k convergence case and GC/codec property tests |
| TLC model check | 0 errors | 0 errors; 3.19M states generated, 1.66M distinct, depth 27 | `spec/CRDT.tla`; counterexample without dominance in ~2 s |
| Local five-node load (no netem) | p99 <= 600 ms steady | p50 35.3 ms, p99 389 ms, p99.9 804 ms, 0 errors | 490 requests, 50 edits/s offered, 10 sessions, 10 s |
| Service integration | Pass | 5 real replica processes + gateway pass | Convergence, formatting, >= 3-service trace, metrics, kill/restart catch-up, GC |

The gap between our merge time and Yjs is expected: Yjs is a mature JavaScript library with packed arrays and native execution, while our implementation is a readable Python tree with dictionary lookups. Both are under the 2 s target, and the brief permits Yjs only as a reference. The compact codec is what brings metadata under the 3x target; the raw pre-GC representation is 6x because each node stores id, origin, char, flags, delete timestamp and format map.

**TABLE VII. TEST AND EVIDENCE MATRIX**

| Test / artifact | Cases | What it checks |
|---|---|---|
| `tests/test_sequence.py` unit tests | 10 tests (+ property test below) | Insert/delete/format/undo, idempotent duplicate apply, out-of-order pending/drain, three-replica wrong-clock scenario in all 6 sync orders |
| `test_convergence_under` (Hypothesis) | 10,000 generated histories | Random concurrent ops, partial merges, undo and formatting: identical snapshots across replicas |
| `tests/test_gc.py` GC tests | 7 tests (+ 2 codec + 1 property) | Leaf collection, offline member blocking, in-flight insert dominance regression, undo-after-GC regression, formatting + concurrent edits, GC + codec roundtrip |
| GC/codec property test (Hypothesis) | 300 generated histories | Random ops, syncs, GC, state export/import (compressed and raw): convergence and snapshot roundtrip |
| `tests/test_service.py` | 1 multi-process suite | 5 real replica processes + gateway: convergence, formatting, >= 3-service trace, Prometheus metrics, kill/restart catch-up, GC |
| `tests/test_fault_stats.py` | 3 tests | Percentile computation and Student-t 95% CI helpers used by campaign |
| `spec/CRDT.tla` + `CRDT.cfg` | 3.19M states generated | TLC invariants `TypeOK`, `GCSafe`, `Convergence`, `QuiescentConverged`; counterexample without dominance |
| `benchmarks/bench_merge.py`, `bench_gc.py`, `reference/bench.mjs` | 100k ops / 50k tombstones | Merge time, metadata ratio, Yjs reference comparison |

The full test suite (`python -m pytest tests -q`) passes 25 tests in about 102 s, dominated by the 10,000-case Hypothesis run; the fast suite (`-k "not convergence_under"`) runs in about 10 s and is what developers run on every change.

## VIII. Fault-Injection Campaign

### A. Methodology

`faults/campaign.py` injects seven fault types against the Docker Compose cluster, five runs each (35 runs total): `node_kill` (kill a replica, observe failover and restart catch-up), `node_pause` (pause a replica for a gray failure), `network_partition` (disconnect a node from peers), `packet_loss` (30% egress loss), `latency_spike` (400 ms egress delay), `cpu_pressure` (CPU burners inside a replica) and `traffic_spike` (20x offered load). Each run starts from a healthy cluster, injects the fault for a fixed window, runs `faults/loadgen.py` with sticky sessions, recovers the fault, and records request latency, error rate and throughput. `faults/stats.py` computes percentiles and Student-t 95% confidence intervals across the five runs; results are written to `faults/results/campaign.json`.

### B. Fault catalogue and campaign design

**TABLE VIII. FAULT TYPES, INJECTION AND OBSERVED DESIGN RESPONSE**

| Fault | Injection | Load window | What we expect to observe |
|---|---|---|---|
| `node_kill` | `docker kill` one replica, restart after window | steady 30 edits/s | Gateway failover raises p99 on that session; after restart, catch-up restores state; error rate near 0 except in-flight requests to killed node |
| `node_pause` | `docker pause` one replica | steady | Gray failure: TCP connects but no reply; gateway timeout triggers failover; p99.9 includes one timeout; peers keep retrying gossip |
| `network_partition` | `docker network disconnect` one node | steady | Isolated node keeps accepting its sticky sessions; other four continue; after reconnect, gossip merges; no divergence |
| `packet_loss` | `tc netem loss 30%` egress on one node | steady | Gossip retries; some client retries/timeouts; p99 rises; convergence after fault clears |
| `latency_spike` | `tc netem delay 400ms` egress on one node | steady | Sessions on that node see ~400 ms extra; others unaffected; no errors unless gateway timeout exceeded |
| `cpu_pressure` | CPU burners inside one replica | steady | That replica's handler slows; p99 on its sessions rises; failover possible if timeout exceeded |
| `traffic_spike` | 20x offered load (200-600 edits/s, 80 sessions) | spike | Latency SLO degrades; errors stay bounded; no crash; queueing dominates |

Each run records the request outcomes from `faults/loadgen.py`: status codes, latency samples and timestamps. `faults/stats.py` computes p50, p99 and p99.9, error rate and achieved throughput for the run, then aggregates across the five runs with a Student-t 95% confidence interval (`n = 5`, four degrees of freedom, t = 2.776). Percentiles are preferred to averages because a single paused node or timeout produces a long tail that a mean would hide; confidence intervals are reported because five runs are a small sample. Fault windows are excluded from the normal SLO budget and reported separately, as stated in Section II.

### C. Hidden-viva fault and demo procedure

The hidden-viva fault is: three replicas edit the same word offline, one has a wrong system clock, then they sync in a random order. Our demo procedure is: (1) start the local cluster or Docker Compose cluster and create three clients with distinct `X-Session-Id` values mapped to three different replicas; (2) disconnect or simply buffer their operations so they edit offline; (3) have all three edit the same word, e.g. insert, delete and format around the same position, while setting one client's environment or replica host clock incorrectly (or noting that the CRDT never reads it); (4) sync in a randomly chosen order by flushing gossip in different permutations; (5) compare `GET /doc` text and runs and `GET /state` snapshots across all replicas, and show identical state. The automated equivalent is `tests/test_sequence.py::VivaScenarioTests`, which checks all six permutations. The same procedure works for the other hidden faults (kill a replica mid-edit, pause a replica, drop packets); the gateway failover and gossip retry paths are visible in logs and traces.

### D. Results and status

The local development environment does not have Docker Desktop, so the full netem cluster campaign must be run on a teammate machine. The harness is complete and YAML-validated; the exact commands are:

```
docker compose up --build -d
python faults/campaign.py --runs 5
python faults/find_trace.py
```

The recorded campaign table (per-fault p50/p99/p99.9, error rate, throughput, 95% CI) will be inserted here from `faults/results/campaign.json`. The local no-netem run already exercises the same gateway, replicas and load generator and recorded 490 requests, 0 errors, p50 35.3 ms, p99 389 ms and p99.9 804 ms. Expected effects from the failure model are: crash-stop and pause raise tail latency on sessions routed to the failed replica until gateway failover; partition, packet loss and latency spike raise gossip retry counts without divergence; CPU pressure raises p99 on one replica; traffic spike increases queueing and may push p99 above the normal SLO while errors stay bounded. The hidden-viva fault (three replicas edit the same word offline, one with a wrong clock, random sync order) is covered by the property/viva tests and by the live demo script in the slides.

## IX. Observability

Every replica and the gateway expose Prometheus metrics, structured JSON logs and OpenTelemetry traces.

**TABLE IX. OBSERVABILITY SIGNALS**

| Signal | Where | Fields / examples | Used for |
|---|---|---|---|
| HTTP metrics | Gateway and replicas `/metrics` | request count, latency histogram by route/status | SLO measurement, error rate, p50/p99/p99.9 |
| Gossip metrics | Replicas | push success/error, duration, peer state, vector lag | Detecting partitions, retries, catch-up |
| CRDT metrics | Replicas | log size, node count, tombstone count, GC collected, pending ops | Storage growth, GC safety and liveness |
| Structured logs | All services (JSON lines) | timestamp, level, service, route, status, latency_ms, session_id, request_id | Reconstructing a failure without free-text parsing |
| Traces | Gateway and replicas via OTLP to Jaeger | W3C traceparent, gateway span, replica apply span, inline gossip spans | Proving one edit crosses >= 3 services during failure |

The metrics include HTTP request counts and latency histograms per route and status, gossip push outcomes (success/error, duration), CRDT log/op counts, GC collected counts and document size. Logs are one JSON object per line with timestamp, level, service, route, status, latency, session id and request id, so a failure can be reconstructed from logs without parsing free text. Traces propagate W3C `traceparent` from the gateway to the replica handling the edit and through inline gossip to peers, so a single edit produces spans across at least three services. The integration test asserts this property, and `faults/find_trace.py` queries Jaeger for a trace that spans at least three services during an injected failure and saves it as evidence. Prometheus scrapes all five replicas and the gateway; Jaeger stores and displays traces; both run as compose services.

## X. Cost

**TABLE X. COST SUMMARY**

| Item | Cost |
|---|---|
| Development and test environment (Docker Compose on team laptops; local cluster runner where Docker is unavailable) | USD 0.00 |
| Software: Python, Node/Yjs reference, Prometheus, Jaeger, Docker/kind | USD 0.00 |
| Cloud VMs or managed services | USD 0.00 |
| **Total actual spend** | **USD 0.00** (ceiling USD 40; 100% headroom) |

Local marginal cost per million requests: at about 65 W package power and 50 req/s, one million requests takes 5.56 h and 0.361 kWh; at USD 0.15/kWh this is about USD 0.05 per million requests. The full fault campaign (7 faults x 5 runs x ~18 s at 30-50 req/s, about 25k requests) consumes about 0.01 kWh, about USD 0.002. Cloud-equivalent on-demand estimate: three `t3.medium` instances (packing two replicas each) plus one `t3.small` for Prometheus/Jaeger cost about USD 0.1456/h; at 50 req/s this is USD 0.81 per million requests, at 200 req/s USD 0.20 per million. An always-on month would be USD 104.8, which exceeds the USD 40 ceiling, which is why the evidence environment is local Docker/kind rather than always-on cloud VMs. The dominant cost drivers at larger scale are full-document responses (100 kB x 200 edits/s = 20 MB/s egress), full-mesh gossip, op-log retention for offline users, and always-on replicas; returning deltas, pushing gossip asynchronously, snapshotting/GC and using local kind/k3d are the mitigations.

## XI. Ethics

**Privacy and data.** The system stores document text, formatting, operation logs and version vectors in plaintext in memory and in state snapshots. It does not collect telemetry beyond operational metrics and logs, and logs contain session ids and routes but not document content. In a real deployment, document content is user data: it should be encrypted at rest and in transit, access-controlled per document, and retention of offline operation logs should be bounded and disclosed. The failure model has no Byzantine protection, so a malicious replica could read or alter all documents it replicates; mutual authentication and op signatures would be required for an untrusted operator.

**Environmental cost.** The local test environment runs on existing laptops and draws about 65 W under load; the entire campaign consumes about 0.01 kWh. A cloud deployment on always-on VMs would consume far more (about USD 105/month at 50 req/s capacity), so the project deliberately measures locally and scales to zero when idle. The main environmental lever is returning deltas and avoiding always-on replicas; full-document responses and full-mesh gossip waste both bandwidth and energy.

**Who is harmed if the system fails.** If an accepting replica crashes before any peer receives an edit, the user loses an acknowledged edit (no quorum acknowledgement), which can cause lost work or conflicting versions in a legal or medical document. During a partition, different replicas show different text until heal; users may see stale content. If GC runs with a brand-new unregistered replica, the new replica can miss tombstones and fail to converge, so membership must be controlled. In a classroom setting, failure of the live demo or missing evidence harms the team's grade; in production, the people harmed are end users who lose edits and operators who must reconcile divergent documents. The design mitigates this with inline push to all reachable peers, restart catch-up, explicit limitations and tests; a quorum mode is the future fix for acknowledged-loss risk.

**Legal and academic integrity.** The implementation is original and does not copy Yjs or Automerge; Yjs is used only as a reference benchmark with citation. Third-party algorithms (RGA, CRDTs, Lamport clocks, LWW registers, Little's law, M/M/c) are cited in the references. AI coding-assistant use is declared in Section XII and in `docs/ai-use.md`, including prompts and produced parts. No personal data from real users is processed; the workload is synthetic. If deployed under GDPR or Pakistan's Personal Data Protection Bill, the team would need a lawful basis, data-subject access/deletion, breach notification and a data processing agreement; the current prototype does not implement those controls and is not production-ready.

## XII. AI Coding Assistant Use Declaration

**Tool and model.** OpenCode coding agent (terminal/IDE harness), model DeepSeek V4.1 Flash (`deepseek-v4.1-flash-free` via provider `opencode`). Session date: 22 December 2025, with follow-up sessions before submission. Every AI-produced change was reviewed by the team member who committed it (`M-Rehan-050`, `alihamza736`, `MSherDilKhan`); tests and benchmarks were executed by the team; no AI-generated benchmark number was accepted without a local run.

**What the AI produced.** AI wrote `crdt/sequence.py` (RGA core, version vectors, `stable()`, leaf-pruning GC, undo), `crdt/codec.py`, `tests/test_sequence.py`, `tests/test_gc.py`, `benchmarks/*`, `service/app.py`, `infra/*`, `docker-compose.yml`, `faults/*`, `scripts/local_cluster.py`, `spec/CRDT.tla` + `CRDT.cfg` + run scripts, `docs/*` and `README.md`/`CONTRIBUTING.md` drafts. The team chose the topic and CRDT variant (RGA), the design decisions (Lamport-only ordering, LWW tombstones, leaf-pruning GC with offline-member blocking, Python implementation), commits/push decisions, and final report/slides edits. The AI was not used for the team's commit authorship, and no AI-generated benchmark number was accepted without execution.

**Prompts (verbatim or faithful summaries).** (1) Initial project setup: "Build and push the CE-439 CEP project (Topic 5: from-scratch Sequence CRDT for offline collaborative editing with rich text and undo) to GitHub repo ... with a 3-member team, meeting the brief's mandatory requirements." (2) Yjs reference: add `benchmarks/reference/bench.mjs` with Yjs 13.6.33 reference only. (3) Tombstone GC + compact state codec so metadata after GC is < 3x document size. (4) System layer: "go" approving a Python sync/API service, 5-node compose across 2 simulated regions with `tc netem` 80-150 ms, Prometheus/logs/OTel, fault campaign and docs. (5) Docs: failure model, SLOs/error budget, sizing, cost, citations, AI-use declaration. (6) Formal correctness evidence: strengthen evidence with a TLA+/PlusCal spec checked by TLC; this session wrote the model, ran TLC, found and fixed the GC dominance and undo/GC issues.

**Mistakes caught and corrected.** `node_modules/` accidentally staged in the Yjs commit and `__pycache__/` in the GC commit were removed and `.gitignore` updated. A wrong OTel propagator import, an RLE decode bug, a gateway round-robin routing bug (replaced with sticky sessions) and a NaN-equality test bug were fixed. The TLA+ model found two real GC bugs (missing local dominance in `stable()`; undelete racing with tombstone GC), both fixed with regression tests. Full details are in `docs/ai-use.md`.

## XIII. Threats to Validity

**Internal validity.** The 10,000-case property test uses Hypothesis's default random generation and shrinking; a different seed or distribution could explore different operation interleavings, although 10,000 cases with shrinking gives good coverage of small histories. The TLC model is bounded (`Replicas = {1,2}`, `MaxOps = 2`, two characters); it is a strong sanity check of the state machine and GC conditions, not an unbounded proof. The local load run uses a closed-loop generator on one laptop without netem, so its latency numbers include client and OS scheduling and do not represent cross-region RTT. The fault campaign harness is validated at the unit level (percentile and confidence-interval helpers, YAML syntax) and the service integration test exercises real processes, but the full Docker campaign results must still be recorded from a machine with Docker Desktop; until then, the campaign table is incomplete.

**External validity.** The deployment has five replicas, one document and 50 simulated users; larger clusters, many documents, heterogeneous hardware and WAN conditions outside 80-150 ms are not measured. Python's GIL and per-replica lock make throughput results specific to CPython; a Go/Rust port would shift the numbers. The full-document response means latency grows with document size, so results at 100k characters may not extrapolate to megabyte documents.

**Construct validity.** SLOs are measured at the gateway as client-observed latency; internal apply time is smaller. Percentiles from five campaign runs are noisy, which is why we report 95% confidence intervals and avoid claims of small differences between fault types. Durability is measured by tests (kill before gossip is documented as a possible loss), not by a hardware power-loss experiment. The "availability" SLO counts non-5xx responses, which treats a slow but eventually successful failover differently from a failed request; both latency and error SLOs must be read together.

**Conclusion validity.** The main claims---convergence under arbitrary delivery order, GC safety, and target benchmark compliance---are supported by independent methods: property tests, a model checker, regression tests for bugs found, and micro-benchmarks. The claim that the system is production-ready is not made; the failure model and Section XIV list the gaps. Where results are pending (Docker fault campaign, teammate commits), the report marks them explicitly rather than estimating them.

## XIV. Limitations and Future Work

The main limitations are: (1) no quorum acknowledgement, so an edit acknowledged by a replica that crashes before gossiping can be lost; (2) membership is fixed at startup and a new replica joining after GC is outside the model; (3) Byzantine replicas are not tolerated; (4) full-document responses and inline full-mesh gossip limit throughput and increase tail latency at larger documents; (5) the Python GIL and per-replica lock cap throughput; (6) the TLA+ model is bounded and checks safety/convergence, not liveness; (7) the netem cluster fault campaign must be executed on a machine with Docker Desktop before final submission.

Future work: return deltas and affected runs from `/edit`; move gossip fan-out off the request path with a bounded queue; add a quorum-acknowledgement mode and WAL/fsync for durability; support dynamic membership with a join protocol that syncs before GC; sign operations for Byzantine protection; port the core to Go/Rust or optimize the Python hot path; add a Porcupine-style linearizability check for the gateway; and run a larger TLC configuration with symmetry reduction.

## XV. Conclusion

We built a complete from-scratch sequence CRDT system for offline collaborative rich-text editing, deployed across five replicas in two simulated regions, with a one-command Docker Compose environment, observability and a fault-injection campaign harness. The core CRDT meets the brief's numeric targets: 100,000 offline operations merge in 0.68 s, metadata after GC is 0.64x compressed / 1.00x raw document size, and 10,000 random concurrent histories plus the hidden-viva clock-skew scenario converge. The TLA+/PlusCal model checked 3.19 million states with no errors and found two real GC safety bugs that are now fixed and regression-tested. Actual spend is USD 0, with a cloud-equivalent cost of USD 0.20-0.81 per million requests. The remaining work before submission is to run the Docker fault campaign and extract a three-service failure trace, have every team member commit their subsystem, and compile this report and the slides to PDF/PowerPoint.

## References

[1] H.-G. Roh, M. Jeon, J.-S. Kim, and J. Lee, "Replicated Data Types for Collaborative Editing," in Proc. ACM SAC, 2011, pp. 213-218.

[2] M. Shapiro, N. Preguica, C. Baquero, and M. Zawirski, "Conflict-free Replicated Data Types," in SSS 2011, LNCS 6976, pp. 386-400.

[3] M. Shapiro, N. Preguica, C. Baquero, and M. Zawirski, "A comprehensive study of Convergent and Commutative Replicated Data Types," INRIA Research Report RR-7506, 2011.

[4] L. Lamport, "Time, Clocks, and the Ordering of Events in a Distributed System," Communications of the ACM, vol. 21, no. 7, pp. 558-565, 1978.

[5] M. Kleppmann and A. R. Beresford, "A Conflict-Free Replicated JSON Datatype," IEEE Trans. Parallel Distrib. Syst., vol. 28, no. 10, pp. 2733-2747, 2017.

[6] M. Kleppmann, "Interleaving anomalies in collaborative text editors," in Proc. PaPoC, 2019.

[7] K. Jahns, "Yjs: A CRDT framework for collaborative editing," https://github.com/yjs/yjs (Yjs 13.6.33 used as reference benchmark only).

[8] J. D. C. Little, "A Proof for the Queuing Formula: L = lambda W," Operations Research, vol. 9, no. 3, pp. 383-387, 1961.

[9] A. K. Erlang, "Solution of some problems in the theory of probabilities of significance in telephone traffic," Post Office Electrical Engineers Journal, 1917.

[10] K. Kingsbury and P. Alvaro, "Elle: Inferring Isolation Anomalies from Experimental Observations," PVLDB, vol. 14, no. 3, 2020; Porcupine linearizability checker, https://github.com/anishathalye/porcupine.

[11] CockroachDB and Yjs documentation on CRDT tombstone GC; Prometheus documentation, https://prometheus.io/docs/; OpenTelemetry Python SDK, https://opentelemetry.io/docs/languages/python/; Jaeger, https://www.jaegertracing.io/docs/.

[12] Linux `tc-netem` manual, https://man7.org/linux/man-pages/man8/tc-netem.8.html.

[13] AWS EC2 On-Demand pricing, https://aws.amazon.com/ec2/pricing/on-demand/ (accessed Dec 2025).

## Appendix A: API and Endpoints

Gateway (`http://localhost:8080`): `POST /edit` accepts JSON actions (`append`, `insert`, `delete`, `format`, `undo`) with optional `X-Session-Id`; `GET /doc` returns text and runs; `GET /healthz`. Replicas (`:8001`-`:8005`): `GET /doc`, `GET /state`, `POST /gossip`, `POST /gc`, `GET /metrics`, `GET /healthz`. Prometheus at `:9090`, Jaeger UI at `:16686`.

## Appendix B: Reproducibility

```
pip install -r requirements-dev.txt -r requirements.txt
python -m pytest tests -q                      # 25 tests including 10k-case property test
python benchmarks/bench_merge.py               # 100k offline op merge
python benchmarks/bench_gc.py                  # GC + metadata overhead
node benchmarks/reference/bench.mjs            # Yjs reference (npm install in benchmarks/reference)
cd spec && ./run_tlc.ps1                       # or ./run_tlc.sh; downloads tla2tools.jar
python scripts/local_cluster.py                # 5-node + gateway cluster without Docker
docker compose up --build -d                   # full cluster with netem + Prometheus + Jaeger
python faults/campaign.py --runs 5             # fault campaign JSON
python faults/find_trace.py                    # >= 3-service failure trace
```

## Appendix C: Team Ownership and Viva Question Bank

Each member owns one subsystem and must be able to explain any part of the code at the viva: (1) CRDT core, undo and codec (`crdt/`), (2) service, gateway, deployment and observability (`service/`, `infra/`, `docker-compose.yml`), (3) correctness model, benchmarks and fault campaign (`spec/`, `benchmarks/`, `faults/`). Commits from all three members are required in the Git history; the final repository and report must record each member's commits and subsystem ownership.

**TABLE XI. SUBSYSTEM OWNERSHIP AND SAMPLE VIVA QUESTIONS**

| Subsystem | Files | Questions the owner should answer |
|---|---|---|
| CRDT core and codec | `crdt/sequence.py`, `crdt/codec.py`, `tests/test_sequence.py`, `tests/test_gc.py` | Why do descending sibling ids give convergence? What happens when an insert's origin is missing? Why does `stable()` need local dominance? Why does undo of delete insert a new node instead of flipping the flag? How does RLE plus zlib reach 0.64x? |
| Service, deployment, observability | `service/app.py`, `infra/*`, `docker-compose.yml`, `scripts/local_cluster.py` | How does sticky routing work and why not round-robin? What happens on gateway timeout? How does restart catch-up detect a new instance? Which metrics/logs/traces prove an edit crossed three services? How is netem applied? |
| Correctness, benchmarks, faults | `spec/CRDT.tla`, `spec/CRDT.cfg`, `benchmarks/*`, `faults/*` | Which invariants does TLC check and what are the bounds? What is the counterexample without dominance? How are percentiles and 95% CIs computed? What are the seven faults and what does each test? Why is Yjs only a reference? |

## Appendix D: API Examples

```
# append a character through the gateway (sticky session)
curl -X POST http://localhost:8080/edit \
  -H "Content-Type: application/json" -H "X-Session-Id: alice" \
  -d '{"action":"append","char":"H"}'

# insert at visible index 1, format [0,2) bold, delete [0,1), undo last action
curl -X POST http://localhost:8080/edit -H "Content-Type: application/json" \
  -H "X-Session-Id: alice" -d '{"action":"insert","index":1,"char":"i"}'
curl -X POST http://localhost:8080/edit -H "Content-Type: application/json" \
  -H "X-Session-Id: alice" -d '{"action":"format","start":0,"end":2,"attr":"bold","value":true}'
curl -X POST http://localhost:8080/edit -H "Content-Type: application/json" \
  -H "X-Session-Id: alice" -d '{"action":"delete","index":0,"end":1}'
curl -X POST http://localhost:8080/edit -H "Content-Type: application/json" \
  -H "X-Session-Id: alice" -d '{"action":"undo"}'

# read document, replica state, metrics, trigger GC on a replica
curl http://localhost:8080/doc
curl http://localhost:8001/state
curl http://localhost:8001/metrics
curl -X POST http://localhost:8001/gc
```

## Appendix E: Artifact Map

| Path | Contents |
|---|---|
| `crdt/sequence.py`, `crdt/codec.py` | RGA CRDT, LWW marks, per-user undo, version vectors, GC, compact state codec |
| `service/app.py` | Replica and gateway HTTP service, gossip, restart catch-up, metrics, JSON logs, OTel traces |
| `docker-compose.yml`, `infra/` | Five replicas, gateway, Prometheus, Jaeger, netem entrypoint and scrape config |
| `scripts/local_cluster.py` | No-Docker five-replica + gateway runner used for local tests and load |
| `spec/` | PlusCal/TLA+ model, TLC config, run scripts, model README with results and counterexample |
| `tests/` | 25 tests: CRDT unit/viva/property tests, GC/codec property tests, 5-process service test, fault-stats tests |
| `benchmarks/` | 100k offline merge benchmark, GC/metadata benchmark, Yjs reference benchmark |
| `faults/` | Load generator, seven-fault campaign, percentile/CI statistics, Jaeger failure-trace finder |
| `docs/` | Failure model, SLOs/error budget, sizing, cost, citations, AI-use declaration |
| `report/`, `slides/` | This report (Markdown source, PDF builder, PDF) and the talk/demo materials |

## Appendix F: Reproducibility Notes and Data Availability

All tests and benchmarks are deterministic or seeded through Hypothesis's default reproducible settings; the TLC model is deterministic for a fixed configuration and worker count (state counts are invariant, timing varies with machine load). The repository is at `https://github.com/M-Rehan-050/CLOUD-CEP-CRDT`. Yjs is installed only under `benchmarks/reference/` and never imported by `crdt/`; the reference benchmark requires `npm install` in that directory. The Docker campaign writes its machine-readable evidence to `faults/results/campaign.json` and `faults/find_trace.py` writes the extracted trace; both should be committed and cited in the final report. No real user data is processed and no paid cloud resources were used; the evidence environment is reproducible on any laptop with Python 3.12 and Docker Desktop.

## Appendix G: Ten-Minute Live Fault Demo Script

**Minutes 0-1: healthy cluster and baseline.** Start `docker compose up --build -d` (or `python scripts/local_cluster.py` as fallback), show `docker compose ps`, `curl http://localhost:8080/healthz`, Prometheus targets at `:9090`, and Jaeger UI at `:16686`. Append a character through the gateway and show `GET /doc` and replica state snapshots identical on all five replicas.

**Minutes 1-3: hidden-viva fault (three offline editors, wrong clock, random sync order).** Use three clients with distinct `X-Session-Id` values routed to three replicas. Buffer or pause their operations so they edit the same word offline; introduce a wrong wall-clock time on one replica host (or explain that the CRDT never reads it). Apply inserts, a delete and a format around the same position on each replica. Sync them in a random order (flush gossip in a permutation chosen live by the examiner). Show that `GET /doc` text and runs and `GET /state` snapshots match on all replicas. Repeat with a second permutation. Point to the automated equivalent `tests/test_sequence.py::VivaScenarioTests` (all six permutations) and the 10,000-case Hypothesis test.

**Minutes 3-5: crash-stop and crash-recovery.** Pick a replica, show which session hashes to it, kill it with `docker kill`, and send edits through the gateway: the gateway fails over, requests succeed with higher latency, and logs show the failover. Restart the container, show catch-up from `/state` and log replay, and verify convergence. Point to the Prometheus request latency panel and the structured logs for the failed and recovered replica.

**Minutes 5-7: gray failure (pause) and partition.** Pause a replica with `docker pause`; send an edit on a session routed to it and show the gateway timeout/failover. Disconnect a node from the network (`docker network disconnect`) and show that both sides continue to accept edits and converge after reconnect. Show the trace in Jaeger that crosses gateway, replica and peer (at least three services) during the failure; `faults/find_trace.py` can extract it.

**Minutes 7-9: packet loss, latency spike, traffic spike.** Apply `tc netem loss 30%`, then `tc netem delay 400ms`, then run the load generator at a 20x rate for a short window; show the p99 change and bounded errors. Show the GC behavior: create tombstones, call `/gc` while one member is offline and show collection is blocked; bring the member back, sync, and show collection proceeds. Show the TLC result slide: 3.19M states, 0 errors, and the dominance counterexample.

**Minutes 9-10: wrap-up and cost.** Show actual spend USD 0 and cost per million requests, and summarize the trade-offs. Keep a pre-recorded backup of the campaign run and the TLC output in case the live network or Docker environment misbehaves.

## Appendix H: Recorded TLC Output (Excerpt)

```
Model checking completed. No error has been found.
3192041 states generated, 1660325 distinct states found, 0 states left on queue.
The depth of the complete state graph search is 27.
The average outdegree of the complete state graph is 1 (minimum is 0,
the maximum is 12 and the 95th percentile is 4).
Finished in 01min 19s
```

Weakened configuration without `LocalDominates` (bounded `MaxOps = 3`, `Chars = {"a"}`, `Cardinality(ops) <= 4`, invariant `GCSafe` only):

```
Error: Invariant GCSafe is violated.
133604 states generated, 63401 distinct states found, 28100 states left on queue.
Finished in 02s
```

## Appendix I: Operational Runbook

**TABLE XII. FAILURE SYMPTOMS, DIAGNOSTICS AND ACTIONS**

| Symptom | First checks | Likely cause | Action |
|---|---|---|---|
| Gateway 5xx or timeout | Gateway logs by request id; replica `/healthz`; Prometheus up metric | Replica killed or paused; gateway timeout too low | Check failover logs; restart/pause recovery; verify next replica serves the session |
| p99 rising on one session | Per-replica latency histogram; CPU; gossip error metric | CPU pressure, netem delay, paused node, large document | Route session elsewhere via failover; remove fault; check document size and consider delta response |
| Replicas disagree after heal | Compare `/state` snapshots; check pending ops count; gossip error logs | Partition not healed, or GC collected an origin for an in-flight insert | Ensure connectivity; inspect `stable()` vectors; do not force GC while members lag; escalate with state snapshots |
| GC collects 0 tombstones | Version vectors, member list, offline member vectors | A member is offline or has not acknowledged delete | Expected with offline member; wait for sync; do not remove member without a join protocol |
| Storage growth | Node/tombstone counts; snapshot size | Offline member blocking GC; long op log | Snapshot/compact; bring offline member online; set retention policy for offline logs |
| Trace missing services | Jaeger search; OTLP exporter errors; traceparent header | Exporter misconfigured or sampling disabled | Check collector endpoint, restart service, verify trace spans in integration test |
| High error rate during spike | Load generator stats; queue depth; CPU/GIL; gateway timeouts | Offered load above capacity; inline fan-out waiting on slow peer | Shed load or scale replicas; move gossip off request path; return deltas |

This runbook is intentionally short: the system is a course-scale prototype, and the main operational invariant is that GC must never run while a known member lags or while an unregistered replica is joining.
