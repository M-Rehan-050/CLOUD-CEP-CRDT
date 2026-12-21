"""Run the 5-replica + gateway cluster locally without Docker (dev/demo fallback).

Ports: replicas 18001-18005, gateway 18080. No tc netem; use docker-compose for
the simulated-region latency runs. Ctrl+C stops everything.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "service" / "app.py"
PORTS = [18001 + i for i in range(5)]
GW_PORT = 18080


def spawn(name: str, port: int, peers: list[str], role: str = "replica") -> subprocess.Popen:
    env = os.environ.copy()
    env.update(
        {
            "ROLE": role,
            "NODE_NAME": name,
            "REGION": "region-a" if port < 18004 else "region-b",
            "PORT": str(port),
            "PEERS": ",".join(peers),
            "NODE_URL": f"http://127.0.0.1:{port}",
            "GOSSIP_INTERVAL": "0.25",
            "REQUEST_TIMEOUT": "1.0",
            "GOSSIP_TIMEOUT": "0.6",
            "CATCHUP_SECONDS": "20",
            "PYTHONUNBUFFERED": "1",
        }
    )
    return subprocess.Popen([sys.executable, str(APP)], env=env, cwd=str(ROOT))


def wait(url: str, timeout: float = 10.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url + "/healthz", timeout=1.0) as resp:
                if resp.status == 200:
                    return
        except Exception:
            pass
        time.sleep(0.1)
    raise TimeoutError(url)


def main() -> None:
    urls = [f"http://127.0.0.1:{p}" for p in PORTS]
    procs = [spawn(f"node{i + 1}", PORTS[i], [u for j, u in enumerate(urls) if j != i]) for i in range(5)]
    procs.append(spawn("gateway", GW_PORT, urls, role="gateway"))
    try:
        for u in urls + [f"http://127.0.0.1:{GW_PORT}"]:
            wait(u)
        print(f"cluster up: gateway http://127.0.0.1:{GW_PORT}  replicas {', '.join(urls)}", flush=True)
        for p in procs:
            p.wait()
    except KeyboardInterrupt:
        pass
    finally:
        for p in procs:
            p.terminate()
        for p in procs:
            try:
                p.wait(timeout=3)
            except Exception:
                p.kill()


if __name__ == "__main__":
    main()
