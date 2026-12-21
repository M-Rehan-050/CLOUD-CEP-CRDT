# Design, Build, Break and Prove
## A From-Scratch Sequence CRDT for Offline Collaborative Editing
- CE-439 Cloud and Distributed Computing, Fall 2025
- Team: M-Rehan-050, alihamza736, MSherDilKhan
- Topic 5: rich text, per-user undo, 7-day offline users, 5 nodes / 2 regions
<!-- notes: 15-minute talk + 10-minute live fault demo. Introduce the team and the three things we will show: a from-scratch RGA CRDT, evidence that it converges and survives faults, and a live fault demo. -->
---
# Problem and hard targets
- Google-Docs-style editor: 50 users, offline up to 7 days
- All replicas converge after any merge order
- Merge 100,000 offline ops in under 2 s
- Metadata under 3x document size after GC
- Hidden viva fault: 3 replicas edit same word offline, one with wrong clock, random sync order
<!-- notes: Emphasise that this is not a presentation-only project: the core algorithm is ours, and the numbers are targets we measure. -->
---
# The conflict
- Tombstones keep convergence but bloat storage
- GC needs coordination; offline users block it
- Strong durability needs quorum; quorum costs latency and availability
- Full-mesh gossip is simple but O(n^2)
- We choose strong eventual consistency, local acknowledgement, and document the trade-offs
<!-- notes: Name the two central conflicts: storage vs convergence, durability vs availability. Our compromise is available-first, with explicit limits. -->
---
# Stakeholders and SLOs
- End user: low latency, no lost work, per-user undo
- Operator: one-command deploy, metrics/logs/traces, bounded storage
- Finance: total spend under USD 40, low cost per 1M requests
- Regulator: privacy, declared AI use, clear failure impact
- SLOs: p50 <= 200 ms, p99 <= 600 ms, p99.9 <= 1500 ms steady; 20 edits/s steady, 20x spike; 99.5% availability
- Error budget: 216 min/month availability; 432 min-equiv p99; 43.2 min-equiv p99.9
<!-- notes: Brief stakeholder table; numbers come from 50 users x 0.4 edits/s and the 80-150 ms cross-region RTT. -->
---
# Failure model
- Tolerated: crash-stop, crash-recovery, partition, 30% packet loss, latency spikes, CPU pressure, 20x traffic spike, pause (gray failure), duplicate ops, 7-day offline, wrong clocks
- Not tolerated: Byzantine replicas, permanent loss of all holders of an op, disk corruption, new replica joining after GC
- No wall clock in the CRDT: Lamport clocks + replica id only
- Durability limit: HTTP 200 after local apply + inline push; lost if accepting replica dies before any peer gets the op
<!-- notes: Be explicit about the durability limit; this is a deliberate availability choice. The hidden-viva wrong-clock fault is irrelevant because we never read wall clock. -->
---
# Architecture
[[ARCH]]
- 5 replicas: node1-3 region-a (netem 40 ms +/- 10 ms), node4-5 region-b (70 ms +/- 15 ms)
- Cross-region RTT ~110 ms +/- 18 ms
- Stateless gateway: sticky routing by X-Session-Id SHA-1 mod N, timeout + failover
- Gossip every 250 ms + inline push; restart catch-up from most up-to-date /state
- Prometheus metrics, JSON logs, OTel traces -> Jaeger
<!-- notes: One command: docker compose up --build -d. The local runner scripts/local_cluster.py runs the same five replicas + gateway without Docker. -->
---
# CRDT core (built from scratch)
- Each char: id = (lamport, replica_id), origin = visible char to its left (or HEAD)
- Document order: preorder walk of origin tree, siblings descending by id
- Insert idempotent; missing origin waits in pending, drains later
- Delete: set_deleted LWW register keyed by op id
- Formatting: LWW register per (char, attr) for bold/italic
- Per-user undo: local stack, emits fresh ops
- Undo of delete inserts a fresh node at old origin (safe after GC)
<!-- notes: Trace why convergence holds: tree depends only on the set of ops. No wall clock. Undo of delete changed from undelete to fresh insert after model checking found the GC race. -->
---
# Tombstone GC and offline users
- Version vectors gossiped with ops
- Collect tombstone only if:
- every known member's vector covers the delete
- local seen dominates every known member's vector (no in-flight insert orphaned)
- tombstone is a leaf of origin tree (leaf pruning)
- Offline member blocks GC of tombstones it has not acknowledged
- State codec: varint deltas, replica table, origin back-distance, RLE + zlib
<!-- notes: The dominance condition was a real bug found by TLA+. An offline member for 7 days means tombstones it has not seen stay; that is the storage-vs-coordination conflict from the brief. -->
---
# Correctness evidence: 10,000 histories + viva fault
- Hypothesis: 10,000 random concurrent histories (insert, delete, format, undo, partial merges, out-of-order delivery)
- Checks identical snapshots across replicas
- GC/codec property test: 300 random histories with GC + state roundtrip
- Hidden-viva test: 3 replicas edit same word offline, wrong clock, all 6 sync orders
- Full test suite: 25 tests pass in ~102 s (10k case ~80 s)
<!-- notes: The property suite is the primary evidence required by the brief. The viva scenario is an explicit test, not just a demo. -->
---
# Correctness evidence: TLA+ / PlusCal model checked by TLC
- Models insert/set_deleted, arbitrary delivery order, pending/drain, RGA ordering, LWW, GC
- Invariants: TypeOK, GCSafe, Convergence, QuiescentConverged
- Result: 3,192,041 states generated, 1,660,325 distinct, depth 27, 0 errors, 78 s
- Without LocalDominates: GCSafe violated in ~2 s (133,604 states generated)
- Model found 2 real bugs: GC orphaned in-flight insert; undelete raced with GC
- Both fixed in Python with regression tests
<!-- notes: Show the counterexample intuition: r2 inserts after b; r1 deletes b; r3 collects b before r2's insert arrives. Without dominance, r3 can never apply the insert. Undelete race fixed by fresh-insert undo. -->
---
# Benchmarks
- Merge 100,000 offline ops: 0.68 s (target < 2 s)
- Yjs 13.6.33 reference only: ~1.5 ms (never imported by crdt/)
- Metadata, 100k live + 50k tombstones:
- before GC: 6.00x raw / 1.11x compressed
- after GC: 1.00x raw / 0.64x compressed (target < 3x)
- 50k tombstones collected
- Local 5-node load, no netem, 50 edits/s offered, 10 sessions, 10 s:
- 490 requests, 0 errors, p50 35.3 ms, p99 389 ms, p99.9 804 ms
<!-- notes: Explain the gap to Yjs: Python vs packed JS; both meet the target. Codec is what meets metadata target. Local load is single laptop without netem, not the cluster campaign result. -->
---
# Sizing: Little's law and M/M/c vs measured
- Steady: 50 users x 0.4 edits/s = 20 edits/s; W <= 0.2 s -> L = 4 edits in flight
- 20x spike: 400 edits/s, W <= 0.4 s -> L = 160
- Per replica: ~20 req/s steady (including gossip), a = 0.30 Erlangs, rho = 0.037 with c = 8, 15 ms service -> wait ~0
- Local closed loop: 10 sessions, 48.9 req/s, mean 204 ms, p50 35 ms, p99 389 ms
- Gap: inline fan-out waits for slowest peer, Python GIL + lock, new TCP per request, thread-per-request tail
- Storage: one offline user 7 days ~242k ops ~29 MB; all 50 ~1.45 GB
<!-- notes: M/M/c assumes independent service and no GIL; it predicted low steady load, but the tail is dominated by fan-out and Python scheduling. -->
---
# Fault-injection campaign
- 7 fault types x 5 runs = 35 runs, 95% CI (Student-t, n=5)
- node_kill, node_pause, network_partition, packet_loss (30%), latency_spike (400 ms), cpu_pressure, traffic_spike (20x)
- Load generator: sticky sessions, records status, latency, throughput
- Faults/stats.py: percentiles + 95% CI; results to faults/results/campaign.json
- Harness ready and validated; full Docker campaign must run on a teammate machine with Docker Desktop
- Local baseline: 490 req, 0 errors, p50 35.3 ms, p99 389 ms, p99.9 804 ms
<!-- notes: Be honest: no Docker on the dev laptop, so cluster numbers are pending. The harness is complete; show the command and JSON schema. -->
---
# Observability
- Prometheus /metrics on gateway and replicas: HTTP count/latency, gossip outcomes, CRDT log/node/GC counts, doc size
- Structured JSON logs: timestamp, level, service, route, status, latency, session_id, request_id
- OTel traces: W3C traceparent gateway -> replica -> peer gossip; exported to Jaeger
- Integration test asserts one trace spans >= 3 services
- faults/find_trace.py extracts a >= 3-service trace during failure
<!-- notes: Point to the test and the trace finder. The trace is the evidence that a failure crosses gateway and replicas, not just one process. -->
---
# Cost and ethics
- Actual spend: USD 0 (budget USD 40, 100% headroom)
- Local marginal: ~USD 0.05 per 1M requests (~65 W, 50 req/s, USD 0.15/kWh)
- Cloud-equivalent: USD 0.20-0.81 per 1M requests on small VMs; always-on month ~USD 105 > budget
- Privacy: plaintext doc state, no document content in logs, no real user data, no production encryption/auth
- Environment: local laptops, campaign ~0.01 kWh; always-on VMs would waste energy
- Harm if failure: acknowledged edit can be lost if accepting replica dies before gossip; stale views during partition
- Academic integrity: original code, Yjs reference only, AI use declared
<!-- notes: Ethics section required by brief: privacy, environmental cost, who is harmed if system fails, plus legal limits. -->
---
# AI use declaration and limitations
- AI assistant: OpenCode coding agent, DeepSeek V4.1 Flash; prompts and produced parts in docs/ai-use.md and report Section XII
- AI wrote code, tests, docs drafts, TLA+ model; team chose design, reviewed, ran tests, commits
- Limitations: no quorum ack/WAL; fixed membership; no Byzantine protection; full-document response; Python GIL; bounded TLC model; cluster campaign pending Docker
- Future work: deltas, async gossip, quorum + WAL, dynamic membership, op signatures, Go/Rust port
<!-- notes: Own the limitations; they are also the future work. Every member should be able to answer code-level questions about their subsystem. -->
---
# Live fault demo (10 minutes)
- 0-1 min: start compose, health, Prometheus, Jaeger, append and show identical state
- 1-3 min: 3 offline editors, wrong clock, random sync order (hidden-viva fault)
- 3-5 min: kill a replica -> gateway failover -> restart catch-up
- 5-7 min: pause (gray failure), partition, show >= 3-service trace in Jaeger
- 7-9 min: packet loss, latency spike, 20x traffic; GC blocked by offline member
- 9-10 min: TLC result + counterexample, cost, Q&A
<!-- notes: Keep a pre-recorded backup of campaign JSON and TLC output. Full script is report Appendix G. -->
---
# Conclusion
- From-scratch RGA CRDT with rich text and per-user undo meets the targets
- 100k merge 0.68 s; metadata 0.64x compressed; 10,000-case convergence + viva fault pass
- TLA+ model: 3.19M states, 0 errors; found and fixed two real GC bugs
- 5 replicas / 2 regions, one-command deploy, observability, 7-fault campaign harness
- Actual cost USD 0; cloud-equivalent USD 0.20-0.81 per 1M requests
- Questions?
<!-- notes: Thank the audience; invite code-level questions for each member. -->
