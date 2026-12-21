"""Benchmark: merge 100,000 offline typing operations into a fresh replica.

Run: python benchmarks/bench_merge.py
"""
from __future__ import annotations

import json
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from crdt.sequence import Replica  # noqa: E402

N = 100_000
TARGET_SECONDS = 2.0


def main() -> int:
    alice = Replica("offline-alice")
    t0 = time.perf_counter()
    for i in range(N):
        alice.append(chr(ord("a") + i % 26))
    gen_s = time.perf_counter() - t0

    wire_ops = json.loads(json.dumps(alice.log))
    bob = Replica("online-bob")
    t0 = time.perf_counter()
    for op in wire_ops:
        bob.apply(op)
    merge_s = time.perf_counter() - t0

    assert bob.text() == alice.text()
    assert bob.snapshot() == alice.snapshot()

    text_bytes = len(alice.text().encode("utf-8"))
    log_bytes = len(json.dumps(alice.log).encode("utf-8"))
    print(f"offline ops generated : {N} in {gen_s:.3f}s")
    print(f"merge into fresh node : {merge_s:.3f}s (target < {TARGET_SECONDS}s)")
    print(f"document size         : {text_bytes} bytes")
    print(f"raw op-log size       : {log_bytes} bytes ({log_bytes / text_bytes:.2f}x doc)")
    print("  note: raw op-log transport size; persisted post-GC state is measured in bench_gc.py")
    ok = merge_s < TARGET_SECONDS
    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
