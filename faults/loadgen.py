"""HTTP load generator for the CRDT gateway.

Each simulated user session is sticky to one replica (X-Session-Id header) and
sends appends with occasional undo, recording (timestamp, latency_ms, ok).
"""
from __future__ import annotations

import argparse
import json
import random
import string
import threading
import time
import urllib.error
import urllib.request

from stats import percentile, summarize


def _post_edit(url: str, session: str, payload: dict, timeout: float = 5.0) -> tuple[bool, float]:
    data = json.dumps(payload).encode()
    req = urllib.request.Request(
        url + "/edit",
        data=data,
        method="POST",
        headers={"Content-Type": "application/json", "X-Session-Id": session},
    )
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            resp.read()
            return resp.status == 200, (time.perf_counter() - t0) * 1000.0
    except Exception:
        return False, (time.perf_counter() - t0) * 1000.0


def run_load(
    gateway: str,
    duration_s: float,
    concurrency: int = 10,
    rate_per_s: float = 30.0,
    seed: int = 0,
    stop_event: threading.Event | None = None,
    tag: str = "base",
) -> list[tuple[float, float, bool]]:
    """Run load for duration_s; returns [(t_since_start, latency_ms, ok), ...]."""
    records: list[tuple[float, float, bool]] = []
    lock = threading.Lock()
    stop = stop_event or threading.Event()
    t0 = time.perf_counter()
    per_worker_rate = rate_per_s / max(1, concurrency)
    interval = 1.0 / per_worker_rate if per_worker_rate > 0 else 0.0

    def worker(idx: int) -> None:
        rng = random.Random(seed * 1000 + idx)
        session = f"{tag}-s{idx}"
        next_send = time.perf_counter()
        while not stop.is_set():
            now = time.perf_counter()
            if now - t0 >= duration_s:
                break
            if interval and now < next_send:
                time.sleep(min(0.02, next_send - now))
                continue
            next_send = now + interval * rng.uniform(0.7, 1.3)
            if rng.random() < 0.1:
                payload = {"action": "undo"}
            else:
                payload = {"action": "append", "char": rng.choice(string.ascii_lowercase)}
            ok, latency = _post_edit(gateway, session, payload)
            with lock:
                records.append((time.perf_counter() - t0, latency, ok))

    threads = [threading.Thread(target=worker, args=(i,), daemon=True) for i in range(concurrency)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    return records


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--gateway", default="http://localhost:8080")
    parser.add_argument("--duration", type=float, default=20.0)
    parser.add_argument("--concurrency", type=int, default=10)
    parser.add_argument("--rate", type=float, default=30.0)
    args = parser.parse_args()
    records = run_load(args.gateway, args.duration, args.concurrency, args.rate)
    summary = summarize(records)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
