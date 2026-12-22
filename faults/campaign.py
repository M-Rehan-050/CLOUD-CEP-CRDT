"""Fault-injection campaign: >= 6 fault types x 5 runs against the compose cluster.

Prerequisite: `docker compose up --build -d` is running (nodes crdt-node1..5,
gateway on localhost:8080). Uses the docker CLI for faults and faults/loadgen.py
for client traffic. Outputs per-run and aggregated percentiles with 95% CIs.

Run: python faults/campaign.py --runs 5 --rate 30
"""
from __future__ import annotations

import argparse
import json
import pathlib
import subprocess
import sys
import threading
import time
import urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from loadgen import run_load  # noqa: E402
from stats import mean_ci95, summarize  # noqa: E402

GATEWAY = "http://localhost:8080"
RESULTS = pathlib.Path(__file__).resolve().parent / "results"
NODE2_NETEM = "delay 40ms 10ms distribution normal"
NODE2 = "crdt-node2"
NODE3 = "crdt-node3"
NODE4 = "crdt-node4"


def docker(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", *args], capture_output=True, text=True, check=check)


def wait_healthy(timeout: float = 60.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(GATEWAY + "/healthz", timeout=1.5) as resp:
                if resp.status == 200:
                    return
        except Exception:
            pass
        time.sleep(0.5)
    raise TimeoutError("gateway not healthy")


def network_name(container: str) -> str:
    out = docker("inspect", "-f", "{{range $k,$v := .NetworkSettings.Networks}}{{$k}}{{end}}", container).stdout.strip()
    return out


def _restore_netem(container: str, spec: str) -> None:
    docker("exec", container, "tc", "qdisc", "replace", "dev", "eth0", "root", "netem", *spec.split(), check=False)


def fault_node_kill() -> tuple:
    return (
        lambda: docker("kill", NODE3),
        lambda: (docker("start", NODE3),),
    )


def fault_node_pause() -> tuple:
    return (
        lambda: docker("pause", NODE3),
        lambda: docker("unpause", NODE3),
    )


def fault_network_partition() -> tuple:
    net = network_name(NODE4)

    def inject() -> None:
        docker("network", "disconnect", net, NODE4)

    def recover() -> None:
        # Restore network connectivity and service DNS alias.
        docker(
            "network", "connect",
            "--alias", "node4", net, NODE4
        )

        # Restore the original Region B network delay.
        docker(
            "exec", NODE4,
            "tc", "qdisc", "replace",
            "dev", "eth0", "root", "netem",
            "delay", "70ms", "15ms",
            "distribution", "normal"
        )

    return inject, recover


def fault_packet_loss() -> tuple:
    return (
        lambda: docker("exec", NODE2, "tc", "qdisc", "replace", "dev", "eth0", "root", "netem", "delay", "40ms", "10ms", "loss", "30%"),
        lambda: _restore_netem(NODE2, NODE2_NETEM),
    )


def fault_latency_spike() -> tuple:
    return (
        lambda: docker("exec", NODE2, "tc", "qdisc", "replace", "dev", "eth0", "root", "netem", "delay", "400ms"),
        lambda: _restore_netem(NODE2, NODE2_NETEM),
    )


def fault_cpu_pressure() -> tuple:
    burn = "import time\n# crdt_cpu_burn\nt=time.time()+30\nwhile time.time()<t: pass"

    def inject() -> None:
        for _ in range(2):
            docker("exec", "-d", NODE2, "python", "-c", burn)

    def recover() -> None:
        docker("exec", NODE2, "pkill", "-f", "crdt_cpu_burn", check=False)

    return inject, recover


def fault_traffic_spike(rate: float, duration: float) -> tuple:
    def inject() -> None:
        stop = threading.Event()
        spike_thread = threading.Thread(
            target=run_load,
            kwargs={"gateway": GATEWAY, "duration_s": duration, "concurrency": 80, "rate_per_s": rate * 20, "seed": 99, "stop_event": stop, "tag": "spike"},
            daemon=True,
        )
        spike_thread.start()
        inject.spike_thread = spike_thread  # type: ignore[attr-defined]

    def recover() -> None:
        pass

    return inject, recover


FAULTS = {
    "node_kill": lambda rate, dur: fault_node_kill(),
    "node_pause": lambda rate, dur: fault_node_pause(),
    "network_partition": lambda rate, dur: fault_network_partition(),
    "packet_loss": lambda rate, dur: fault_packet_loss(),
    "latency_spike": lambda rate, dur: fault_latency_spike(),
    "cpu_pressure": lambda rate, dur: fault_cpu_pressure(),
    "traffic_spike": lambda rate, dur: fault_traffic_spike(rate, dur),
}


def run_once(name: str, args: argparse.Namespace) -> dict:
    inject, recover = FAULTS[name](args.rate, args.fault_duration)
    total = args.warmup + args.fault_duration + args.recover + 2.0
    records: list[tuple[float, float, bool]] = []
    holder: dict = {}

    def load() -> None:
        holder["records"] = run_load(
            GATEWAY, total, concurrency=args.concurrency, rate_per_s=args.rate, seed=hash(name) % 1000, tag="base"
        )

    th = threading.Thread(target=load)
    th.start()
    time.sleep(args.warmup)
    t_inject = time.perf_counter()
    inject()
    time.sleep(args.fault_duration)
    t_recover = time.perf_counter()
    try:
        recover()
    except Exception as exc:  # keep the campaign going, record the error
        print(f"  recover error: {exc}")
    th.join()
    records = holder.get("records", [])
    fault_summary = summarize(records, args.warmup, args.warmup + args.fault_duration)
    overall = summarize(records)
    return {"fault": name, "fault_window": fault_summary, "overall": overall, "inject_duration_s": t_recover - t_inject}


def aggregate(runs: list[dict]) -> dict:
    metrics = ["p50_ms", "p99_ms", "p999_ms", "error_rate", "rps", "requests"]
    out = {}
    for metric in metrics:
        values = [run["fault_window"][metric] for run in runs]
        out[metric] = mean_ci95(values)
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--rate", type=float, default=30.0)
    parser.add_argument("--concurrency", type=int, default=10)
    parser.add_argument("--warmup", type=float, default=4.0)
    parser.add_argument("--fault-duration", type=float, default=8.0)
    parser.add_argument("--recover", type=float, default=4.0)
    parser.add_argument("--faults", default=",".join(FAULTS))
    parser.add_argument("--out", default=str(RESULTS / "campaign.json"))
    args = parser.parse_args()

    RESULTS.mkdir(exist_ok=True)
    wait_healthy()
    results: dict[str, dict] = {}
    for name in [f.strip() for f in args.faults.split(",") if f.strip()]:
        runs = []
        for run_idx in range(args.runs):
            print(f"[{name}] run {run_idx + 1}/{args.runs} ...", flush=True)
            runs.append(run_once(name, args))
            time.sleep(3.0)  # let the cluster settle and converge
            wait_healthy()
        results[name] = {"runs": runs, "aggregate_95ci": aggregate(runs)}

    payload = {"config": vars(args), "results": results}
    pathlib.Path(args.out).write_text(json.dumps(payload, indent=2), encoding="utf-8")

    print("\n=== Fault campaign summary (fault window, mean +- 95% CI over runs) ===")
    print(f"{'fault':<18} {'p50 ms':>14} {'p99 ms':>14} {'p99.9 ms':>14} {'error rate':>14} {'rps':>12}")
    for name, data in results.items():
        agg = data["aggregate_95ci"]

        def cell(key: str, digits: int = 1) -> str:
            m, c = agg[key]["mean"], agg[key]["ci95"]
            return f"{m:.{digits}f}±{c:.{digits}f}"

        print(f"{name:<18} {cell('p50_ms'):>14} {cell('p99_ms'):>14} {cell('p999_ms'):>14} {cell('error_rate', 3):>14} {cell('rps'):>12}")
    print(f"\nsaved: {args.out}")


if __name__ == "__main__":
    main()
