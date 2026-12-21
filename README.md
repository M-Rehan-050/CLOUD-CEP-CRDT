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
| Per-user undo (insert, delete, format) | Done - undo of delete reinserts a fresh node, so it stays safe after tombstone GC |
| Wall-clock independence (Lamport clocks only; ±500 ms skew and wrong clocks have zero effect) | Done |
| Property-based convergence test: 10,000 random concurrent histories (Hypothesis) | Done — passing |
| Hidden-viva scenario test: 3 replicas edit same word offline, wrong clock, all 6 sync orders | Done — passing |
| Merge 100,000 offline ops in < 2 s | Done — ~0.68 s on dev laptop |
| Tombstone GC (version-vector stability + local-dominance condition; offline members block GC) + compact state codec (`crdt/codec.py`) | Done - TLC-checked; 50k tombstones collected; metadata after GC **0.64× compressed / 1.00× raw** of a 100 kB random-text doc (target < 3×) |
| Yjs reference benchmark (`benchmarks/reference/bench.mjs`, Yjs 13.6.33, reference only) | Done — Yjs merges 100k offline ops in ~1.5 ms; ours ~0.68 s (both under the 2 s target) |
| 5 replica nodes across 2 simulated regions + gateway (`docker-compose.yml`, `service/app.py`, `infra/`) | Done — 5-node local integration test passes (edits, formatting, kill/restart catch-up, GC) |
| Observability: Prometheus `/metrics`, structured JSON logs, OpenTelemetry traces across gateway + replicas | Done — integration test asserts one trace spans ≥3 services; Jaeger + Prometheus in compose |
| Fault campaign harness: 7 fault types × 5 runs, percentiles + 95% CI (`faults/`) | Harness ready; needs Docker run on a teammate machine for the recorded results |
| TLA+/PlusCal model (`spec/CRDT.tla`, TLC) | Done — 3.19M states generated, 1.66M distinct, depth 27, 0 errors; removing the dominance condition violates `GCSafe` |

## Quick start

```powershell
pip install -r requirements-dev.txt -r requirements.txt
python -m pytest tests -q -k "not convergence_under"   # fast unit, GC, service, fault-stats tests (~10 s)
python -m pytest tests -q -k "convergence_under"       # 10,000-case Hypothesis run (~70 s)
python benchmarks/bench_merge.py                       # 100k-op offline merge benchmark
python benchmarks/bench_gc.py                          # tombstone GC + metadata overhead benchmark
node benchmarks/reference/bench.mjs                    # Yjs reference (needs npm install in benchmarks/reference)
```

## Design in one paragraph

Every typed character is a node with a globally unique id `(lamport, replica_id)` and an `origin` = the visible character to its left when it was typed (or `HEAD`). The document order is a pre-order walk of the origin tree with siblings sorted by descending id. Since the tree depends only on the *set* of applied ops, any delivery/merge order converges to identical state (strong eventual consistency). Deletions are tombstones; the deleted flag is an LWW register keyed by op id, so concurrent deletes converge. Formatting is an LWW register per `(character, attribute)`. Undo is per-replica: each user's local actions push undo entries onto their own stack, and undo emits fresh ops that gossip normally. Undoing an insert or format emits a `set_deleted TRUE` / `format` op; undoing a delete inserts a fresh node with the old char and active formatting at the same origin, because the old tombstone may already have been garbage-collected. No wall clock is ever read.

**Garbage collection**: replicas gossip version vectors; `Replica.gc()` removes a tombstone only once every known member's vector covers its delete, the local replica dominates every known member's vector (so no in-flight insert referencing the tombstone as origin can be orphaned), and it has no remaining children in the origin tree (leaf pruning). An offline member (e.g. away 7 days) blocks collection of tombstones it has not acknowledged — the storage-vs-coordination conflict from the brief. `export_state()` writes a compact binary snapshot (run-length encoding for sequential typing + zlib); the 100k-op benchmark persists at 0.64× document size after GC.

## Correctness evidence

- **Property-based convergence**: 10,000 random concurrent histories (insert, delete, format, undo, partial syncs, out-of-order delivery) checked with Hypothesis in `tests/test_sequence.py`.
- **Hidden-viva fault**: 3 replicas edit the same word offline, one with a wrong system clock, all sync orders converge (`tests/test_sequence.py::VivaScenarioTests`).
- **TLA+/PlusCal model**: `spec/CRDT.tla` models insert/set_deleted generation, out-of-order delivery with pending/drain, RGA ordering, and GC. TLC checks `TypeOK`, `GCSafe`, `Convergence`, and `QuiescentConverged`: 3,192,041 states generated, 1,660,325 distinct, depth 27, 0 errors in 78 s. Removing the local-dominance condition from `GCAllowed` yields a `GCSafe` counterexample in ~2 s, matching the Python regression test for an in-flight insert referencing a collected tombstone. See `spec/README.md`.
- **GC + undo**: the model also exposed that undelete (`set_deleted FALSE`) races with tombstone GC; undo of delete now reinserts fresh nodes, with regression test `test_undo_delete_after_peer_gc_converges`.

## Repository layout

```
crdt/sequence.py          core CRDT implementation (no external CRDT deps)
crdt/codec.py             compact binary state codec + run-length encoding
service/app.py            replica + gateway HTTP service (metrics, JSON logs, OTel traces)
infra/Dockerfile          service image (adds iproute2 for tc netem)
infra/entrypoint.sh       applies tc netem delay per node, then starts the service
infra/prometheus.yml      Prometheus scrape config for 5 replicas + gateway
docker-compose.yml        5 replicas (region-a: 40ms±10ms, region-b: 70ms±15ms => cross-region RTT ~110ms) + gateway + Prometheus + Jaeger
faults/loadgen.py         sticky-session HTTP load generator
faults/campaign.py        7 fault types x 5 runs, percentiles + 95% CI
faults/stats.py           percentile + Student-t 95% CI helpers
faults/find_trace.py      extracts a >=3-service failure trace from Jaeger
scripts/local_cluster.py  run the 5-node + gateway cluster locally without Docker
docs/failure-model.md     faults tolerated / not tolerated, durability semantics
docs/slos.md              SLIs, SLOs, error budget (minutes), measured evidence
docs/sizing.md            Little's law / M/M/c estimate vs measured, storage sizing
docs/cost.md              actual spend (USD 0) and cost per 1M requests
docs/citations.md         references (RGA, CRDTs, Lamport, Yjs, queueing, pricing)
docs/ai-use.md            AI coding assistant declaration (prompts + parts produced)
spec/CRDT.tla            PlusCal/TLA+ model of RGA ops, pending/drain, GC
spec/CRDT.cfg            TLC constants and invariants
spec/README.md           model scope, TLC results, dominance counterexample
spec/run_tlc.ps1|.sh     one-command TLC run (downloads tla2tools.jar if missing)
report/report.md|.pdf    IEEE-format report draft (12 pages; Docker campaign table pending)
report/build_report.py   ReportLab two-column IEEE-style PDF builder
slides/slides.md|.pptx   18-slide 15-min talk + 10-min demo script and speaker notes
slides/build_slides.py   python-pptx deck builder
tests/test_sequence.py    unit tests, viva fault scenario, 10k-case property test
tests/test_gc.py          GC, version-vector stability, codec tests + property test
tests/test_service.py     5-node + gateway end-to-end test (real local processes)
benchmarks/bench_merge.py 100,000 offline op merge benchmark
benchmarks/bench_gc.py    tombstone GC + metadata overhead benchmark
benchmarks/reference/     Yjs reference benchmark (comparison only, never imported by crdt/)
CONTRIBUTING.md           team workflow, branching and ownership
```

## Running the cluster (needs Docker Desktop)

```bash
docker compose up --build -d          # one command: 5 replicas + gateway + Prometheus + Jaeger
curl http://localhost:8080/healthz
curl -X POST http://localhost:8080/edit -H "Content-Type: application/json" -d '{"action":"append","char":"H"}'
python faults/campaign.py --runs 5    # fault campaign -> faults/results/campaign.json
python faults/find_trace.py           # saves a >=3-service failure trace
```

Endpoints: gateway `http://localhost:8080`, replicas `:8001`–`:8005`, Prometheus `:9090`, Jaeger UI `:16686`. Netem delays give cross-region RTT ≈ 110 ms ± 18 ms (inside the required 80–150 ms); the entrypoint falls back with a warning if `NET_ADMIN` is unavailable.

## Remaining brief requirements (roadmap)

- [ ] Recorded cluster evidence from the Docker run (fault campaign JSON, failure trace, screenshots)
- [x] Written failure model (`docs/failure-model.md`)
- [x] SLOs + error budget in minutes (`docs/slos.md`)
- [x] Back-of-envelope sizing (Little's law / M/M/c) vs measured (`docs/sizing.md`)
- [x] Cost report (`docs/cost.md`): actual spend USD 0; ≈ USD 0.05–0.81 per 1M requests
- [x] Citations (`docs/citations.md`) and AI-use declaration (`docs/ai-use.md`)
- [x] TLA+/PlusCal model (TLC) - `spec/CRDT.tla`, 0 errors; dominance condition shown necessary
- [~] Report draft (12 pp IEEE PDF, `report/report.pdf`), 18-slide deck (`slides/slides.pptx`), demo script, ethics and AI-use sections - fill Docker campaign table and have all members review before submission

See [CONTRIBUTING.md](CONTRIBUTING.md) for how teammates collaborate.
