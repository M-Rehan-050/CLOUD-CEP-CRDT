# TLA+ / PlusCal model of the RGA CRDT and tombstone GC

`CRDT.tla` is the model-checked specification of the core replica state
machine. The PlusCal source is embedded at the top of the file (between
`(*--algorithm CRDT` and `end algorithm; *)`); `pcal.trans` has been run and the
translated TLA+ follows below it. `CRDT.cfg` is the TLC configuration.

## What is modelled

- Replicas generate `insert` and `set_deleted` ops with Lamport ids
  `<<clock, replica>>`.
- Ops are delivered in arbitrary order from a shared pool; delivery is
  idempotent and out-of-order ops wait in `pending` until their origin/target
  exists, then drain.
- RGA document order: preorder walk of the origin tree, siblings sorted
  descending by id (`Before`).
- LWW `set_deleted` (monotonic deletes: an undo of a delete is modelled as a
  fresh insert, which is what the Python implementation does).
- Tombstone GC with two safety conditions: the delete timestamp is seen by
  every member (`DeleteSeenByAll`), the local replica dominates every member's
  known version vector (`LocalDominates`), and the node is a leaf (`Leaf`).

## Invariants

- `TypeOK` — logs, pending sets and node maps are well-formed.
- `GCSafe` — no pending insert references an already-collected tombstone.
- `Convergence` — replicas with the same log render the same text.
- `QuiescentConverged` — once every replica has every op, no op is pending and
  all replicas render the same text.

## Run

```powershell
# from spec/
.\run_tlc.ps1
```

or

```bash
cd spec && ./run_tlc.sh
```

The script downloads `tla2tools.jar` if missing (Java 11+ required; verified
with Java 21). TLC is run with `-deadlock` because the model intentionally
terminates when every replica has generated `MaxOps` ops.

Recorded result (2026-12-22, `Replicas = {1,2}`, `MaxOps = 2`,
`Chars = {"a","b"}`, 4 workers):

```
Model checking completed. No error has been found.
3192041 states generated, 1660325 distinct states found, 0 states left on queue.
The depth of the complete state graph search is 27.
Finished in 01min 18s
```

Fingerprint collision probability reported by TLC on the recorded run:
~1.4e-7 (optimistic) / ~1.5e-5 (actual fingerprint estimate).

## Counterexample check for the dominance condition

Removing `LocalDominates(r)` from `GCAllowed` and using a small bounded config
(`MaxOps = 3`, `Chars = {"a"}`, `CONSTRAINT OpsBound` with
`OpsBound == Cardinality(ops) <= 4`) makes TLC violate `GCSafe` in ~2 s
(133,604 states generated, 63,401 distinct). A replica collects a deleted
leaf while a peer's insert that references it as origin is still in flight;
when that insert arrives its origin is gone and it stays pending forever.
The Python regression test for the same scenario is
`tests/test_gc.py::GcTests::test_gc_waits_for_in_flight_insert_referencing_tombstone`.

The model also exposed that "undelete" via `set_deleted FALSE` is unsafe with
tombstone GC: a tombstone can be collected at one replica before another
replica's undo emits the resurrection op, and the collector can never apply it.
Undo of a delete therefore restores the text by inserting a fresh node (and
re-applying its active formatting marks) instead of flipping the old node's
deleted flag. Regression test:
`tests/test_gc.py::GcTests::test_undo_delete_after_peer_gc_converges`.

## Scope and limitations

- Membership is fixed at startup (`add_member`); a replica joining after GC is
  outside the model and outside the current implementation.
- Formatting marks and per-user undo are not modelled as separate variables.
  Undo of a delete is a fresh insert (covered); undo of insert/format emits
  `set_deleted TRUE` / `format` on live nodes, which is the monotonic case
  already covered by the model.
- The model checks safety and convergence. It does not prove that GC ever
  collects every eligible tombstone (liveness), only that any GC step it takes
  preserves `GCSafe` and convergence.
- Model bounds (`Replicas = {1,2}`, `MaxOps = 2`, 2 chars) are small; the
  unbounded argument for RGA convergence is the standard tree-order argument,
  and the model check is a bounded sanity check of the state machine plus GC
  conditions.
