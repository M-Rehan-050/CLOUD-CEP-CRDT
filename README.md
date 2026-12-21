# CLOUD-CEP-CRDT

**Design, Build, Break and Prove: A Fault-Tolerant Distributed System Under Adversarial, Quantified Constraints**

**Topic 5 — Sequence CRDT for offline collaborative editing with rich text and undo.**

A Google-Docs-style collaborative editor where up to 50 users edit the same document, including users who are offline for up to 7 days. The sequence CRDT is built **from scratch** by the team (RGA-style); Yjs or Automerge are **not** used in the implementation and appear only as reference benchmarks.

## What is implemented (Milestone 1: CRDT core)

| Feature | Status |
|---|---|
| RGA sequence CRDT (`crdt/sequence.py`), ids = `(lamport, replica_id)` | Done |
| Insert, delete (tombstones), out-of-order & duplicate delivery | Done |
| Rich-text marks (`bold`, `italic`) — LWW register per char/attr | Done |
| Per-user undo (insert, delete, format) emitting inverse ops | Done |
| Wall-clock independence (Lamport clocks only; ±500 ms skew and wrong clocks have zero effect) | Done |
| Property-based convergence test: 10,000 random concurrent histories (Hypothesis) | Done — passing |
| Hidden-viva scenario test: 3 replicas edit same word offline, wrong clock, all 6 sync orders | Done — passing |
| Merge 100,000 offline ops in < 2 s | Done — ~0.87 s on dev laptop |
| Tombstone GC (version-vector stability; offline members block GC) + compact state codec (`crdt/codec.py`) | Done — 50k tombstones collected; metadata after GC **0.64× compressed / 1.00× raw** of a 100 kB random-text doc (target < 3×) |
| Yjs reference benchmark (`benchmarks/reference/bench.mjs`, Yjs 13.6.33, reference only) | Done — Yjs merges 100k offline ops in ~1.5 ms; ours ~0.68 s (both under the 2 s target) |

## Quick start

```powershell
pip install -r requirements-dev.txt
python -m pytest tests -q -k "not convergence_under"   # fast unit + viva tests (~1 s)
python -m pytest tests -q -k "convergence_under"       # 10,000-case Hypothesis run (~70 s)
python benchmarks/bench_merge.py                       # 100k-op offline merge benchmark
python benchmarks/bench_gc.py                          # tombstone GC + metadata overhead benchmark
node benchmarks/reference/bench.mjs                    # Yjs reference (needs npm install in benchmarks/reference)
```

## Design in one paragraph

Every typed character is a node with a globally unique id `(lamport, replica_id)` and an `origin` = the visible character to its left when it was typed (or `HEAD`). The document order is a pre-order walk of the origin tree with siblings sorted by descending id. Since the tree depends only on the *set* of applied ops, any delivery/merge order converges to identical state (strong eventual consistency). Deletions are tombstones; the deleted flag is an LWW register keyed by op id, which lets undo restore a deleted character without resurrecting it over concurrent deletes. Formatting is an LWW register per `(character, attribute)`. Undo is per-replica: each user's local actions push inverse actions onto their own stack, and undo emits fresh ops that gossip normally. No wall clock is ever read.

**Garbage collection**: replicas gossip version vectors; `Replica.gc()` removes a tombstone only once every known member's vector covers its delete and it has no remaining children in the origin tree (leaf pruning). An offline member (e.g. away 7 days) blocks collection of tombstones it has not acknowledged — the storage-vs-coordination conflict from the brief. `export_state()` writes a compact binary snapshot (run-length encoding for sequential typing + zlib); the 100k-op benchmark persists at 0.64× document size after GC.

## Repository layout

```
crdt/sequence.py          core CRDT implementation (no external CRDT deps)
crdt/codec.py             compact binary state codec + run-length encoding
tests/test_sequence.py    unit tests, viva fault scenario, 10k-case property test
tests/test_gc.py          GC, version-vector stability, codec tests + property test
benchmarks/bench_merge.py 100,000 offline op merge benchmark
benchmarks/bench_gc.py    tombstone GC + metadata overhead benchmark
benchmarks/reference/     Yjs reference benchmark (comparison only, never imported by crdt/)
CONTRIBUTING.md           team workflow, branching and ownership
```

## Remaining brief requirements (roadmap)

- [ ] 5+ node deployment across 2 simulated regions with 80–150 ms RTT (`tc netem`) and a real editor/API front end
- [ ] Written failure model + SLOs/error budget (p50/p99/p99.9 latency, throughput, availability, durability)
- [ ] Back-of-envelope sizing (Little's law / M/M/c) vs measured results
- [ ] TLA+/PlusCal model (TLC) and/or Porcupine-style linearizability check
- [ ] Fault-injection campaign: 6 fault types × 5 runs with 95% CIs
- [ ] Observability: Prometheus metrics, structured logs, OpenTelemetry traces (one trace across 3 services during a failure)
- [ ] Cost report (< USD 40 total, cost per 1M requests) — local kind/k3d or free tiers
- [ ] Yjs reference benchmark (for comparison only)

See [CONTRIBUTING.md](CONTRIBUTING.md) for how teammates collaborate.
