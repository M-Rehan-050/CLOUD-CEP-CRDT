"""Benchmark: metadata overhead before and after tombstone GC.

Workload: one replica types 150,000 chars offline, deletes the last 50,000
(typing mistakes), then syncs with a second replica. Both acknowledge, run
GC, and we compare serialized state size against live document size.

Run: python benchmarks/bench_gc.py
"""
from __future__ import annotations

import pathlib
import random
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from crdt.sequence import Replica  # noqa: E402

LIVE = 100_000
DELETED = 50_000
TARGET_RATIO = 3.0


def main() -> int:
    alice = Replica("alice")
    rng = random.Random(42)  # deterministic, non-repetitive text (honest compression)
    alphabet = "abcdefghijklmnopqrstuvwxyz "
    for _ in range(LIVE + DELETED):
        alice.append(rng.choice(alphabet))
    bob = Replica("bob")
    bob.merge(alice)
    alice.add_member("bob")
    bob.add_member("alice")
    alice.merge(bob)

    # 50k typos at the end are deleted, then both replicas acknowledge.
    alice.delete(LIVE, LIVE + DELETED)
    bob.merge(alice)
    alice.merge(bob)

    doc_bytes = len(alice.text().encode("utf-8"))
    pre_compressed = len(alice.export_state(compress=True))
    pre_raw = len(alice.export_state(compress=False))

    removed_a = alice.gc()
    removed_b = bob.gc()
    assert removed_a == removed_b == DELETED, (removed_a, removed_b)
    assert alice.snapshot() == bob.snapshot()
    assert alice.text() == bob.text()

    post_compressed = len(alice.export_state(compress=True))
    post_raw = len(alice.export_state(compress=False))
    restored = Replica.from_state("fresh", alice.export_state())
    assert restored.snapshot() == alice.snapshot()

    print(f"live document          : {doc_bytes} bytes ({LIVE} chars)")
    print(f"tombstones collected   : {removed_a}")
    print(f"before GC  compressed  : {pre_compressed} bytes ({pre_compressed / doc_bytes:.2f}x)")
    print(f"before GC  raw binary  : {pre_raw} bytes ({pre_raw / doc_bytes:.2f}x)")
    print(f"after GC   compressed  : {post_compressed} bytes ({post_compressed / doc_bytes:.2f}x)")
    print(f"after GC   raw binary  : {post_raw} bytes ({post_raw / doc_bytes:.2f}x)")
    ok = post_compressed / doc_bytes < TARGET_RATIO
    print(f"target: persisted metadata < {TARGET_RATIO}x document size -> {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
