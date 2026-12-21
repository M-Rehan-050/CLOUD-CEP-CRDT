"""End-to-end test: 5 replica processes + gateway with metrics/logs/traces.

Runs real service/app.py processes on localhost (no Docker required), checks:
  - edits through the gateway converge on all 5 replicas
  - one trace crosses >= 3 distinct services (gateway + replica nodes)
  - Prometheus /metrics exposes request and gossip series
  - a killed replica restarts and catches up
  - GC runs after all replicas acknowledge a delete
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "service" / "app.py"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def http(method: str, url: str, body: dict | None = None, timeout: float = 10.0) -> tuple[int, dict]:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read() or b"{}")


def wait_http(url: str, timeout: float = 10.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            status, _ = http("GET", url, timeout=1.0)
            if status == 200:
                return
        except Exception:
            pass
        time.sleep(0.1)
    raise TimeoutError(f"service did not start: {url}")


class ServiceIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp(prefix="crdt-spans-")
        self.procs: list[subprocess.Popen] = []
        self.n = 5
        self.ports = [free_port() for _ in range(self.n)]
        self.urls = [f"http://127.0.0.1:{p}" for p in self.ports]
        self.gw_port = free_port()
        self.gw = f"http://127.0.0.1:{self.gw_port}"

    def tearDown(self) -> None:
        for proc in self.procs:
            try:
                proc.terminate()
            except Exception:
                pass
        for proc in self.procs:
            try:
                proc.wait(timeout=3)
            except Exception:
                proc.kill()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _spawn(self, name: str, region: str, port: int, peers: list[str], role: str = "replica") -> subprocess.Popen:
        env = os.environ.copy()
        env.update(
            {
                "ROLE": role,
                "NODE_NAME": name,
                "REGION": region,
                "PORT": str(port),
                "PEERS": ",".join(peers),
                "NODE_URL": f"http://127.0.0.1:{port}",
                "GOSSIP_INTERVAL": "0.1",
                "REQUEST_TIMEOUT": "1.0",
                "GOSSIP_TIMEOUT": "0.4",
                "GATEWAY_TIMEOUT": "5.0",
                "CATCHUP_SECONDS": "10",
                "OTEL_TRACES_FILE": str(Path(self.tmp) / f"spans-{name}.jsonl"),
                "PYTHONUNBUFFERED": "1",
            }
        )
        proc = subprocess.Popen(
            [sys.executable, str(APP)],
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        self.procs.append(proc)
        return proc

    def _docs(self) -> list[dict]:
        docs = []
        for url in self.urls:
            try:
                docs.append(http("GET", url + "/doc", timeout=1.0)[1])
            except Exception:
                docs.append({"text": None, "runs": None, "ops": 0})
        return docs

    def _wait_converged(self, timeout: float = 10.0, require_all: bool = True) -> list[dict]:
        deadline = time.time() + timeout
        docs = self._docs()
        while time.time() < deadline:
            docs = self._docs()
            live = [d for d in docs if d["text"] is not None]
            needed = self.n if require_all else 1
            if (
                len(live) >= needed
                and len({d["text"] for d in live}) == 1
                and len({json.dumps(d["runs"]) for d in live}) == 1
                and all(d["ops"] > 0 for d in live)
            ):
                return docs
            time.sleep(0.15)
        raise AssertionError(f"replicas did not converge: {[d['text'] for d in docs]}")

    def test_full_system(self) -> None:
        # 3 nodes in region-a, 2 in region-b
        regions = ["region-a", "region-a", "region-a", "region-b", "region-b"]
        node_procs: list[subprocess.Popen] = []
        for i in range(self.n):
            peers = [u for j, u in enumerate(self.urls) if j != i]
            node_procs.append(self._spawn(f"node{i + 1}", regions[i], self.ports[i], peers))
        for url in self.urls:
            wait_http(url + "/healthz")
        gw_proc = self._spawn("gateway", "region-a", self.gw_port, self.urls, role="gateway")
        wait_http(self.gw + "/healthz")

        # 1. edits through gateway converge on all 5 replicas
        for ch in "Hello":
            status, body = http("POST", self.gw + "/edit", {"action": "append", "char": ch})
            self.assertEqual(status, 200, body)
        status, body = http("POST", self.gw + "/edit", {"action": "insert", "index": 0, "char": ">"})
        self.assertEqual(status, 200, body)
        self._wait_converged()  # position-dependent edit needs a synced replica
        status, body = http("POST", self.gw + "/edit", {"action": "format", "start": 1, "end": 3, "attr": "bold", "value": True})
        self.assertEqual(status, 200, body)
        docs = self._wait_converged()
        self.assertEqual(docs[0]["text"], ">Hello")
        self.assertEqual(len({json.dumps(d["runs"]) for d in docs}), 1)

        # 2. one trace crosses >= 3 distinct services
        spans = []
        for f in Path(self.tmp).glob("spans-*.jsonl"):
            for line in f.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    spans.append(json.loads(line))
        by_trace: dict[str, set[str]] = {}
        for span in spans:
            by_trace.setdefault(span["trace_id"], set()).add(span["service"])
        wide = {tid: svcs for tid, svcs in by_trace.items() if len(svcs) >= 3}
        self.assertTrue(wide, f"no trace crossed 3 services; traces={ {k: sorted(v) for k, v in by_trace.items()} }")
        self.assertTrue(any("gateway" in svcs for svcs in wide.values()))

        # 3. Prometheus metrics present
        with urllib.request.urlopen(self.urls[0] + "/metrics", timeout=2) as resp:
            metrics = resp.read().decode()
        self.assertIn("crdt_requests_total", metrics)
        self.assertIn("crdt_gossip_requests_total", metrics)
        self.assertIn("crdt_gossip_duration_seconds", metrics)

        # 4. killed replica restarts and catches up
        node_procs[2].terminate()
        node_procs[2].wait(timeout=5)
        status, body = http("POST", self.gw + "/edit", {"action": "append", "char": "!"})
        self.assertEqual(status, 200, body)
        self._wait_converged(require_all=False)
        peers = [u for j, u in enumerate(self.urls) if j != 2]
        restarted = self._spawn("node3", regions[2], self.ports[2], peers)
        node_procs[2] = restarted
        wait_http(self.urls[2] + "/healthz")
        deadline = time.time() + 12
        while time.time() < deadline:
            try:
                if http("GET", self.urls[2] + "/doc")[1]["text"] == ">Hello!":
                    break
            except Exception:
                pass
            time.sleep(0.2)
        docs = self._wait_converged()
        self.assertEqual(docs[2]["text"], ">Hello!")

        # 5. delete + GC after acknowledgements propagate
        status, body = http("POST", self.gw + "/edit", {"action": "delete", "index": 0})
        self.assertEqual(status, 200, body)
        self._wait_converged()
        self.assertEqual(self._docs()[0]["text"], "Hello!")
        time.sleep(0.8)  # let version vectors propagate
        removed = 0
        for _ in range(3):
            for url in self.urls:
                status, body = http("POST", url + "/gc", {})
                self.assertEqual(status, 200, body)
                removed += body.get("removed", 0)
            time.sleep(0.3)
        self.assertGreater(removed, 0)
        self.assertEqual({d["text"] for d in self._docs()}, {"Hello!"})

        gw_proc.terminate()


if __name__ == "__main__":
    unittest.main()
