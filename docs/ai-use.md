# AI coding assistant use declaration

The brief requires teams to declare AI coding assistant use, including the
prompts and which parts of the deliverable the AI produced. This file is that
declaration; the same content must appear in the final report.

## Tool and model

- **Assistant**: OpenCode coding agent (terminal/IDE harness), model
  **DeepSeek V4.1 Flash** (`deepseek-v4.1-flash-free` via provider `opencode`).
- **Session date**: 22 December 2025 (and any follow-up sessions before the
  submission date; each session's prompts are listed below).
- **Human oversight**: every AI-produced change was reviewed by the team member
  who committed it (`M-Rehan-050`, `alihamza736`, `MSherDilKhan`); tests and
  benchmarks were executed by the team; no AI-generated benchmark number was
  accepted without a local run.

## What the AI produced

| Part | AI involvement | Human verification |
|---|---|---|
| `crdt/sequence.py` — RGA core (ids, origin tree, preorder walk, tombstones, LWW marks, per-replica undo) | AI-written from the team's design decisions | Unit tests, hidden-viva scenario, 10,000-case Hypothesis convergence test |
| `crdt/sequence.py` — version vectors, `stable()`, leaf-pruning `gc()`, `add_member`, `merge_vectors`, `export_state`/`from_state` | AI-written; GC semantics decided with the team (offline member blocks GC, leaf pruning) | `tests/test_gc.py` (10 tests incl. 300-case Hypothesis roundtrip), `benchmarks/bench_gc.py` |
| `crdt/codec.py` — binary state codec (varint deltas, replica table, origin back-distance, RLE for sequential typing, zlib) | AI-written | Codec roundtrip tests, 300-case property test, benchmark |
| `tests/test_sequence.py`, `tests/test_gc.py` | AI-written tests for the above | Run with pytest/Hypothesis |
| `benchmarks/bench_merge.py`, `benchmarks/bench_gc.py` | AI-written | Run and recorded by the team |
| `benchmarks/reference/bench.mjs` — Yjs 13.6.33 reference benchmark | AI-written | Run by the team (`node benchmarks/reference/bench.mjs`) |
| `service/app.py` — replica + gateway HTTP service, gossip, catch-up, Prometheus metrics, JSON logs, OpenTelemetry tracing | AI-written | `tests/test_service.py` (5 real processes + gateway), manual load runs |
| `infra/Dockerfile`, `infra/entrypoint.sh`, `infra/prometheus.yml`, `docker-compose.yml` — 5 nodes + gateway + Prometheus + Jaeger, `tc netem` delays | AI-written; validated YAML; **Docker run pending on a machine with Docker Desktop** | To be verified by a team member with Docker |
| `faults/loadgen.py`, `faults/campaign.py`, `faults/stats.py`, `faults/find_trace.py` — 7 faults × 5 runs, percentiles, Student-t 95 % CI, Jaeger trace finder | AI-written | `tests/test_fault_stats.py`; full campaign pending Docker run |
| `scripts/local_cluster.py` — no-Docker local cluster runner | AI-written | Used for the local measured run in `docs/sizing.md` |
| `docs/failure-model.md`, `docs/slos.md`, `docs/sizing.md`, `docs/cost.md`, `docs/citations.md`, this file | AI-written from team decisions and measured results | Team to review before submission; measured cluster fields to be replaced with campaign JSON |
| `spec/CRDT.tla`, `spec/CRDT.cfg`, `spec/run_tlc.*`, `spec/README.md` - PlusCal/TLA+ model of RGA ops, pending/drain, LWW delete, GC; TLC invariants and dominance counterexample | AI-written from the team's CRDT/GC design | TLC run (3.19M states, 0 errors); counterexample check without `LocalDominates`; regression tests in `tests/test_gc.py` |
| `report/report.md`, `report/report.pdf`, `slides/slides.md`, `slides/slides.pptx` - IEEE-format report draft (12 pages) and 18-slide talk + demo script with speaker notes | AI-drafted from team design decisions and measured results | Team must review, fill the Docker campaign table, verify every number, and own the final prose/slides |
| `README.md`, `CONTRIBUTING.md` | AI-written | Team review |

**Not produced by AI**: the team's choice of topic and CRDT variant (RGA), the
design decisions (Lamport-only ordering, LWW tombstones, leaf-pruning GC with
offline-member blocking, Python implementation), the team's commits and push
decisions, and any final report prose/slides that the team writes or edits.

## Prompts used (verbatim or faithful summaries)

The session ran in the repo `C:\Users\mreha\develop\CLOUD-CEP-CRDT` with the
following user turns (earlier session turns summarized from the checkpoint):

1. **Initial project setup** — "Build and push the CE-439 CEP project (Topic 5:
   from-scratch Sequence CRDT for offline collaborative editing with rich text
   and undo) to GitHub repo `https://github.com/M-Rehan-050/CLOUD-CEP-CRDT.git`
   with a 3-member team, meeting the brief's mandatory requirements."
   → AI set up the repo, `crdt/sequence.py`, tests, benchmarks, README,
   CONTRIBUTING, and pushed initial commits; invited the two teammates as
   collaborators.
2. **Yjs reference** — AI added `benchmarks/reference/bench.mjs` and
   `package.json`/lock (Yjs 13.6.33 reference only), fixed an accidental
   `node_modules` commit.
3. **Tombstone GC + codec** — continuation of the agreed plan: "Tombstone GC +
   compact state codec so metadata overhead after GC is < 3× document size."
   → AI implemented version vectors, GC, codec, tests, benchmarks, fixed
   failing tests, ran the 10,000-case property test, pushed `a263772`.
4. **System layer** — user: "go" (approving the proposed next milestone:
   "Python sync/API service wrapping the CRDT + 5-node `docker-compose` across 2
   simulated regions with `tc netem` 80–150 ms + Prometheus/logs/OTel, then
   fault campaign + docs").
   → AI wrote `service/app.py`, `infra/*`, `docker-compose.yml`, `faults/*`,
   `scripts/local_cluster.py`, `tests/test_service.py`,
   `tests/test_fault_stats.py`, and `docs/*`; ran local tests and a local load
   run; pushed `412a623`.
5. **Docs** — continuation of the approved plan (fault model, SLOs/error budget,
   sizing, cost, citations, AI-use declaration).
6. **Formal correctness evidence** - continuation: "strengthen correctness
   evidence with a TLA+/PlusCal spec model-checked by TLC." AI wrote
   `spec/CRDT.tla` + `CRDT.cfg`, ran `pcal.trans` and TLC, found two real GC
   issues (missing local-dominance condition; undelete racing with tombstone
   GC), fixed `crdt/sequence.py::stable()` and the undo-of-delete encoding,
   added regression tests, and documented the results in `spec/README.md`.

## AI mistakes caught and corrected during the work

- `node_modules/` accidentally staged in the Yjs benchmark commit → removed
  from the index, `.gitignore` updated, commit amended, force-with-lease push.
- `__pycache__/` accidentally staged in the GC commit → removed from the index,
  `.gitignore` updated, amended, force-with-lease push.
- Wrong import path for `TraceContextTextMapPropagator` → fixed after a
  startup failure.
- RLE decode bug (`for _ in range(rd.uvarint())` evaluated lazily) → fixed to
  read the node count once and loop on `len(nodes)`.
- Gateway round-robin routing broke sequential edits (different replicas saw
  different prefixes) → replaced with session-sticky routing and failover.
- Test bug in `test_fault_stats.py` asserting NaN equality → fixed.
- GC safety bug found by the TLA+ model: `stable(ts)` only checked that members
  saw the delete, not that the local replica had seen every op members knew
  about. An in-flight insert referencing a tombstone could be orphaned after
  GC. Fixed by adding the local-dominance check to `stable()` and adding the
  regression test `test_gc_waits_for_in_flight_insert_referencing_tombstone`.
- Undelete/GC race found by the TLA+ model: undo of delete emitted
  `set_deleted FALSE` against the old node, which could already be collected at
  a peer. Fixed by making undo of delete insert a fresh node at the old origin
  (with active formatting) and adding `test_undo_delete_after_peer_gc_converges`.

## Statement

All AI use was for code generation, test generation, documentation drafting and
benchmark scaffolding, under the direct instruction and review of the team. The
team is responsible for the correctness, originality and integrity of the
submitted work. This declaration is intended to be appended (as required) to the
final report.

## SyncWrite Collaborative Editor

Run the complete application:

```sh
docker compose -f docker-compose.yml -f docker-compose.editor.yml up -d --build

## Step 3 — Update the AI-use declaration

```powershell
@'

## Frontend and Browser Integration

AI assistance was used to implement and troubleshoot
the React frontend, browser CRDT, undo engine,
IndexedDB persistence, service worker, synchronization
API, monitoring dashboard, and Docker deployment.

Muhammad Rehan performed the implementation and
verification experiments on the development computer.
