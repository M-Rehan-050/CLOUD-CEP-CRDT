"""Find a failure trace crossing >= 3 services in Jaeger and save it as evidence.

Run after the cluster is up (Jaeger UI http://localhost:16686):
  python faults/find_trace.py
Writes faults/results/failure_trace.json
"""
from __future__ import annotations

import json
import pathlib
import sys
import urllib.request

JAEGER = "http://localhost:16686"
RESULTS = pathlib.Path(__file__).resolve().parent / "results"


def main() -> int:
    url = f"{JAEGER}/api/traces?service=gateway&limit=200&lookback=3600"
    with urllib.request.urlopen(url, timeout=10) as resp:
        data = json.loads(resp.read())
    traces = data.get("data") or []
    best = None
    for trace in traces:
        processes = trace.get("processes", {})
        services = {p.get("serviceName") for p in processes.values()}
        errors = sum(
            1
            for span in trace.get("spans", [])
            for tag in span.get("tags", [])
            if tag.get("key") == "error" and str(tag.get("value")).lower() == "true"
        )
        spans_with_error_status = sum(
            1 for span in trace.get("spans", []) if any(t.get("key") == "otel.status_code" and t.get("value") == "ERROR" for t in span.get("tags", []))
        )
        error_count = errors + spans_with_error_status
        score = (len(services), error_count, len(trace.get("spans", [])))
        if best is None or score > best[0]:
            best = (score, trace, sorted(s for s in services if s), error_count)
    if best is None:
        print("no traces found yet; generate traffic and retry")
        return 1
    _, trace, services, error_count = best
    RESULTS.mkdir(exist_ok=True)
    out = RESULTS / "failure_trace.json"
    out.write_text(json.dumps(trace, indent=2), encoding="utf-8")
    print(f"trace {trace.get('traceID')}: services={services} spans={len(trace.get('spans', []))} errors={error_count}")
    print(f"saved: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
