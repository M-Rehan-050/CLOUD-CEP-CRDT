# Contributing

## Team workflow

1. Clone: `git clone https://github.com/MRehan230638/CLOUD-CEP-CRDT.git`
2. Branch per feature: `feat/gc`, `feat/bench-yjs`, `docs/failure-model`, `infra/k3d-netem`, ...
3. Small commits (`feat:`, `fix:`, `test:`, `docs:`, `bench:`).
4. Run the checks before pushing:
   ```powershell
   python -m pytest tests -q -k "not convergence_under"
   python -m pytest tests -q -k "convergence_under"
   python benchmarks/bench_merge.py
   ```
5. Open a Pull Request to `main`; one teammate reviews; squash-merge.

## Rules

- Do not add `yjs`, `automerge`, `pycrdt`, `y_py` or any CRDT library to the implementation. Yjs lives only under `benchmarks/reference/`.
- Never read wall-clock time in `crdt/` — ids come from Lamport counters only.
- Any behaviour change in `crdt/` needs a test; convergence logic must keep the 10,000-case property test green.

## Adding contributors (write access)

Only the repository owner can invite collaborators. On GitHub:
**Settings → Collaborators → Add people**, enter each teammate's GitHub username, give them write access, and have them accept the invite.

## Suggested ownership for the brief

| Area | Files / deliverables |
|---|---|
| CRDT core, formatting, undo | `crdt/sequence.py`, `tests/` |
| Tombstone GC + metadata budget | `crdt/` GC module, benchmarks |
| Yjs reference benchmark | `benchmarks/reference/` (Node) |
| Cluster + netem deployment (5 nodes, 2 regions) | `infra/` |
| TLA+ spec / linearizability checks | `specs/` |
| Fault-injection campaign + statistics | `faults/` |
| Observability (Prometheus, logs, OTel traces) | `observability/` |
| SLOs, sizing, cost report | `docs/` |
