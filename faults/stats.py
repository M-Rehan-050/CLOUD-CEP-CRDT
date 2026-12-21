"""Percentile and confidence-interval helpers for the fault campaign."""
from __future__ import annotations

import math

# Two-sided 95% Student-t critical values for small samples (df = n - 1).
T95 = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262}


def percentile(values: list[float], q: float) -> float:
    """Nearest-rank percentile (q in 0..1)."""
    if not values:
        return float("nan")
    ordered = sorted(values)
    rank = max(0, min(len(ordered) - 1, math.ceil(q * len(ordered)) - 1))
    return ordered[rank]


def mean_ci95(values: list[float]) -> dict[str, float]:
    """Mean and 95% confidence interval half-width (t-distribution)."""
    n = len(values)
    if n == 0:
        return {"mean": float("nan"), "ci95": float("nan"), "n": 0}
    mean = sum(values) / n
    if n == 1:
        return {"mean": mean, "ci95": float("nan"), "n": 1}
    var = sum((v - mean) ** 2 for v in values) / (n - 1)
    sd = math.sqrt(var)
    t = T95.get(n - 1, 1.96)
    return {"mean": mean, "ci95": t * sd / math.sqrt(n), "n": n}


def summarize(records: list[tuple[float, float, bool]], t0: float = 0.0, t1: float | None = None) -> dict:
    """Summarize (timestamp_s, latency_ms, ok) records within [t0, t1]."""
    window = [r for r in records if r[0] >= t0 and (t1 is None or r[0] <= t1)]
    latencies = [r[1] for r in window if r[2]]
    errors = sum(1 for r in window if not r[2])
    span = (t1 if t1 is not None else (max((r[0] for r in window), default=t0))) - t0
    return {
        "requests": len(window),
        "errors": errors,
        "error_rate": errors / len(window) if window else 0.0,
        "rps": len(window) / span if span > 0 else 0.0,
        "p50_ms": percentile(latencies, 0.50),
        "p99_ms": percentile(latencies, 0.99),
        "p999_ms": percentile(latencies, 0.999),
    }
