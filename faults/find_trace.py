import json
import pathlib
import subprocess
import urllib.request

JAEGER = "http://localhost:16686"
RESULTS = pathlib.Path(__file__).resolve().parent / "results"


def main():
    logs = subprocess.run(
        [
            "docker", "compose", "logs",
            "--no-color", "--tail", "5000", "gateway"
        ],
        capture_output=True,
        text=True,
        check=True
    ).stdout

    trace_ids = []

    for line in reversed(logs.splitlines()):
        if '"upstream_failed"' not in line:
            continue

        try:
            event = json.loads(line[line.index("{"):])
            trace_id = event.get("trace_id")

            if trace_id and trace_id not in trace_ids:
                trace_ids.append(trace_id)

        except (ValueError, KeyError):
            continue

    print("Failure trace candidates:", len(trace_ids))

    for trace_id in trace_ids[:30]:
        try:
            url = f"{JAEGER}/api/traces/{trace_id}"

            with urllib.request.urlopen(url, timeout=10) as response:
                data = json.loads(response.read())

            for trace in data.get("data", []):
                processes = trace.get("processes", {})
                spans = trace.get("spans", [])

                services = {
                    processes.get(
                        span.get("processID"), {}
                    ).get("serviceName")
                    for span in spans
                }

                services.discard(None)

                if len(services) >= 3:
                    RESULTS.mkdir(exist_ok=True)

                    path = RESULTS / "failure_trace.json"

                    path.write_text(
                        json.dumps(trace, indent=2),
                        encoding="utf-8"
                    )

                    print("Failure trace found:", trace_id)
                    print("Services:", sorted(services))
                    print("Service count:", len(services))
                    print("Spans:", len(spans))
                    print("Saved:", path)

                    return 0

        except Exception as error:
            print("Skipping trace:", trace_id, error)

    print("No qualifying failure trace found.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())