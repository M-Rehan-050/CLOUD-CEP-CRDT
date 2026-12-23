"""CRDT collaboration service: replica nodes + gateway with metrics, logs, traces.

Roles (env ROLE):
  replica  - holds a Replica, accepts local edits, gossips ops to peers,
             serves /doc, /state, /gc, /metrics, /healthz.
  gateway  - client entry point; proxies /edit and /doc to replicas with retry.

Observability:
  - Prometheus metrics on every node at GET /metrics
  - structured JSON logs to stdout (one line per event, includes trace_id)
  - OpenTelemetry traces; export via OTEL_EXPORTER_OTLP_ENDPOINT (OTLP/HTTP)
    and/or JSON lines via OTEL_TRACES_FILE (used by local tests/demos).
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import threading
import time
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)
from opentelemetry import trace
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    SimpleSpanProcessor,
    SpanExporter,
    SpanExportResult,
)
from opentelemetry.trace import SpanKind, Status, StatusCode

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from crdt.sequence import Replica  # noqa: E402
from service.sync_protocol import (  # noqa: E402
    decode_sync_request,
    decode_sync_exchange,
    select_sync_delta,
    validate_operations,
    check_conflicts,
)

SERVICE_NAME = "crdt"
PROPAGATOR = TraceContextTextMapPropagator()
_LOG_LOCK = threading.Lock()


class HTTPError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


# --------------------------------------------------------------------- logging
def log_event(level: str, event: str, **fields: Any) -> None:
    span_ctx = trace.get_current_span().get_span_context()
    trace_id = format(span_ctx.trace_id, "032x") if span_ctx.is_valid else None
    record = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "level": level,
        "service": os.environ.get("NODE_NAME", SERVICE_NAME),
        "event": event,
        "trace_id": trace_id,
        **fields,
    }
    with _LOG_LOCK:
        sys.stdout.write(json.dumps(record, default=str) + "\n")
        sys.stdout.flush()


# --------------------------------------------------------------------- tracing
class JsonlSpanExporter(SpanExporter):
    """Append finished spans as JSON lines (for local evidence and tests)."""

    def __init__(self, path: str, service: str) -> None:
        self.path = path
        self.service = service
        self._lock = threading.Lock()

    def export(self, spans) -> SpanExportResult:
        with self._lock, open(self.path, "a", encoding="utf-8") as fh:
            for span in spans:
                ctx = span.get_span_context()
                fh.write(
                    json.dumps(
                        {
                            "service": self.service,
                            "name": span.name,
                            "trace_id": format(ctx.trace_id, "032x"),
                            "span_id": format(ctx.span_id, "016x"),
                            "parent_id": format(span.parent.span_id, "016x")
                            if span.parent
                            else None,
                            "kind": span.kind.name,
                            "start_ns": span.start_time,
                            "end_ns": span.end_time,
                            "status": span.status.status_code.name,
                            "attributes": {k: str(v) for k, v in (span.attributes or {}).items()},
                        }
                    )
                    + "\n"
                )
        return SpanExportResult.SUCCESS

    def shutdown(self) -> None:
        return None


def setup_tracing(service_name: str, region: str) -> trace.Tracer:
    provider = TracerProvider(
        resource=Resource.create({"service.name": service_name, "region": region})
    )
    endpoint = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT", "").strip()
    if endpoint:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

        url = endpoint if endpoint.endswith("/v1/traces") else endpoint.rstrip("/") + "/v1/traces"
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=url)))
    traces_file = os.environ.get("OTEL_TRACES_FILE", "").strip()
    if traces_file:
        provider.add_span_processor(SimpleSpanProcessor(JsonlSpanExporter(traces_file, service_name)))
    trace.set_tracer_provider(provider)
    return trace.get_tracer("crdt.service")


# ----------------------------------------------------------------- HTTP client
def http_request(
    method: str,
    url: str,
    body: Any = None,
    headers: dict[str, str] | None = None,
    timeout: float = 2.0,
) -> tuple[int, bytes]:
    hdrs = {"Content-Type": "application/json"}
    data: bytes | None = None
    if body is not None:
        data = body if isinstance(body, (bytes, bytearray)) else json.dumps(body).encode()
    if headers:
        allowed_headers = {
            "traceparent",
            "tracestate",
            "x-session-id",
            "x-instance-id",
        }

        hdrs.update({
            key: value
            for key, value in headers.items()
            if key.lower() in allowed_headers
        })
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status, resp.read()


# ------------------------------------------------------------------------ node
class Node:
    def __init__(self, name: str, role: str, region: str, peers: list[str], registry: CollectorRegistry) -> None:
        self.name = name
        self.role = role
        self.region = region
        self.peers = peers
        self.registry = registry
        self.tracer = trace.get_tracer("crdt.service")
        self.timeout = float(os.environ.get("REQUEST_TIMEOUT", "2.0"))
        self.gossip_timeout = float(os.environ.get("GOSSIP_TIMEOUT", str(self.timeout)))
        self.gateway_timeout = float(os.environ.get("GATEWAY_TIMEOUT", "5.0"))
        self.gossip_interval = float(os.environ.get("GOSSIP_INTERVAL", "0.25"))
        self._stop = threading.Event()
        self._rr = 0
        self._rr_lock = threading.Lock()

        self.m_requests = Counter(
            "crdt_requests_total", "HTTP requests", ["service", "method", "route", "status"], registry=registry
        )
        self.m_duration = Histogram(
            "crdt_request_duration_seconds",
            "HTTP request duration",
            ["service", "route"],
            registry=registry,
            buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.2, 0.3, 0.5, 0.75, 1.0, 2.0, 5.0, 10.0),
        )
        self.m_gossip = Counter(
            "crdt_gossip_requests_total", "Gossip pushes", ["service", "peer", "result"], registry=registry
        )
        self.m_gossip_dur = Histogram(
            "crdt_gossip_duration_seconds", "Gossip push duration", ["service", "peer"], registry=registry
        )
        self.m_chars = Gauge("crdt_doc_chars", "Visible characters in local replica", ["service", "region"], registry=registry)
        self.m_ops = Gauge("crdt_log_ops", "Operations in local op log", ["service", "region"], registry=registry)
        self.m_gc = Counter("crdt_gc_collected_total", "Tombstones collected by GC", ["service"], registry=registry)
        self.m_state = Gauge("crdt_state_bytes", "Compressed state snapshot size", ["service"], registry=registry)

        self.lock = threading.RLock()
        self.replica = Replica(name) if role == "replica" else None
        self.instance_id = uuid.uuid4().hex
        self.advertise_url = os.environ.get("NODE_URL", "").rstrip("/")
        self.sent: dict[str, int] = {peer: 0 for peer in peers}
        self.sent_lock = threading.Lock()
        self.peer_instances: dict[str, str] = {}
        self._pool: ThreadPoolExecutor | None = None
        self._update_gauges()

    # ------------------------------------------------------------- lifecycle
    def start(self) -> None:
        if self.role == "replica":
            self._pool = ThreadPoolExecutor(max_workers=max(4, min(32, len(self.peers) * 4)))
            threading.Thread(target=self._gossip_loop, daemon=True).start()

    def stop(self) -> None:
        self._stop.set()
        if self._pool is not None:
            self._pool.shutdown(wait=False)

    def _gossip_loop(self) -> None:
        if self.peers:
            self._catch_up()
        while not self._stop.wait(self.gossip_interval):
            self._push_pending()

    def _catch_up(self) -> None:
        """On restart, recover replica state from peers."""
        if os.environ.get("EDITOR_SYNC") == "1":
            self._catch_up_editor()
            return
        deadline = time.monotonic() + float(os.environ.get("CATCHUP_SECONDS", "15"))
        while time.monotonic() < deadline and not self._stop.is_set():
            best: tuple[int, str] | None = None
            for peer in self.peers:
                try:
                    status, body = http_request("GET", peer + "/doc", timeout=self.timeout)
                    if status == 200:
                        info = json.loads(body)
                        ops = int(info.get("ops", 0))
                        if ops > 0 and (best is None or ops > best[0]):
                            best = (ops, peer)
                except Exception:
                    continue
            with self.lock:
                if len(self.replica.log) > 0:
                    return  # already has state (restored or received via gossip)
            if best is not None:
                peer = best[1]
                try:
                    status, data = http_request("GET", peer + "/state", timeout=self.timeout)
                    if status == 200 and data:
                        restored = Replica.from_state(self.name, data)
                        with self.lock:
                            if len(self.replica.log) > 0:
                                return
                            self.replica = restored
                        log_event("info", "state_restored", peer=peer, bytes=len(data), chars=len(restored.text()))
                        self._update_gauges()
                        return
                except Exception:
                    pass
            self._stop.wait(0.3)

    # --------------------------------------------------------------- gossip
    def _vectors_snapshot(self) -> dict[str, dict[str, int]]:
        with self.lock:
            return {member: dict(vec) for member, vec in self.replica.vectors.items()}

    def _merge_response_vectors(self, vectors: dict[str, dict[str, int]]) -> None:
        if vectors:
            with self.lock:
                self.replica.merge_vectors(vectors)

    def _advance_sent(self, peer: str, start: int, count: int) -> None:
        with self.sent_lock:
            if self.sent.get(peer, 0) == start:
                self.sent[peer] = start + count

    def _send_gossip(self, peer: str, ops: list[dict[str, Any]], vectors: dict[str, dict[str, int]], carrier: dict[str, str] | None) -> bool:
        headers = dict(carrier) if carrier else {}
        headers["X-Instance-Id"] = self.instance_id
        parent = PROPAGATOR.extract(carrier=carrier) if carrier else None
        t0 = time.perf_counter()
        try:
            with self.tracer.start_as_current_span(f"gossip -> {peer}", context=parent, kind=SpanKind.CLIENT) as span:
                span.set_attribute("service.name", self.name)
                span.set_attribute("peer", peer)
                span.set_attribute("ops.count", len(ops))
                PROPAGATOR.inject(headers)
                status, body = http_request(
                    "POST",
                    peer + "/gossip",
                    {"from": self.name, "from_url": self.advertise_url, "ops": ops, "vectors": vectors},
                    headers=headers,
                    timeout=self.gossip_timeout,
                )
            if status != 200:
                raise RuntimeError(f"status {status}")
            payload = json.loads(body)
            if payload.get("resync"):
                # Peer restarted (new instance id): resend our whole log to it.
                with self.sent_lock:
                    self.sent[peer] = 0
            self._merge_response_vectors(payload.get("vectors") or {})
            self.m_gossip.labels(self.name, peer, "ok").inc()
            return True
        except Exception as exc:
            self.m_gossip.labels(self.name, peer, "error").inc()
            log_event("warning", "gossip_failed", peer=peer, error=str(exc))
            return False
        finally:
            self.m_gossip_dur.labels(self.name, peer).observe(time.perf_counter() - t0)

    def _push_pending(self) -> None:
        for peer in self.peers:
            with self.sent_lock:
                start = self.sent.get(peer, 0)
            with self.lock:
                log = self.replica.log
                if start >= len(log):
                    continue
                ops = list(log[start:])
            if self._send_gossip(peer, ops, self._vectors_snapshot(), None):
                self._advance_sent(peer, start, len(ops))

    def broadcast(self, start, ops, carrier):
        """Respond after the first successful peer acknowledgement."""
        if not ops or not self.peers or self._pool is None:
            return

        vectors = self._vectors_snapshot()

        def work(peer):
            success = self._send_gossip(
                peer, ops, vectors, carrier
            )
            if success:
                self._advance_sent(peer, start, len(ops))
            return success

        futures = [
            self._pool.submit(work, peer)
            for peer in self.peers
        ]

        for future in as_completed(futures):
            if future.result():
                return

    # --------------------------------------------------------------- metrics
    def _update_gauges(self) -> None:
        if self.role != "replica" or self.replica is None:
            return
        with self.lock:
            chars = len(self.replica.text())
            ops = len(self.replica.log)
        self.m_chars.labels(self.name, self.region).set(chars)
        self.m_ops.labels(self.name, self.region).set(ops)

    # -------------------------------------------------------------- dispatch
    def _json(self, status: int, payload: Any) -> tuple[int, bytes, str]:
        return status, json.dumps(payload).encode(), "application/json"

    def dispatch(self, method: str, route: str, body: bytes, carrier: dict[str, str]) -> tuple[int, bytes, str]:

        editor_mode = (
            os.environ.get("EDITOR_SYNC") == "1"
        )

        if editor_mode:

            if method == "GET" and route == "/cluster":
                if self.role == "gateway":
                    return self._cluster_status()

                raise HTTPError(
                    404,
                    "Cluster status is gateway-only",
                )

            if method == "GET" and route == "/operations":
                if self.role != "replica":
                    raise HTTPError(
                        404,
                        "Operations endpoint is replica-only",
                    )

                with self.lock:
                    return self._json(
                        200,
                        {
                            "operations": list(
                                self.replica.log
                            )
                        },
                    )

            if method == "POST" and route == "/sync":

                if self.role == "replica":
                    return self._handle_sync(
                        body,
                        carrier,
                    )

                try:
                    decode_sync_request(body)
                except (ValueError, TypeError, KeyError) as exc:
                    raise HTTPError(
                        400,
                        f"Invalid sync request: {exc}",
                    ) from exc

                return self._forward(
                    "POST",
                    "/sync",
                    body,
                    carrier,
                )

            if method == "POST" and route == "/gc":
                raise HTTPError(
                    409,
                    "GC disabled during offline editor mode",
                )

            if method == "POST" and route == "/edit":
                raise HTTPError(
                    409,
                    "Use /sync during editor mode",
                )

        if method == "GET":
            if route == "/healthz":
                return self._json(200, {"ok": True, "node": self.name, "role": self.role, "region": self.region})
            if route == "/metrics":
                return 200, generate_latest(self.registry), CONTENT_TYPE_LATEST
            if self.role == "replica":
                if route == "/doc":
                    with self.lock:
                        text = self.replica.text()
                        runs = [[run, list(attrs)] for run, attrs in self.replica.runs()]
                        return self._json(
                            200,
                            {
                                "node": self.name,
                                "region": self.region,
                                "text": text,
                                "runs": runs,
                                "chars": len(text),
                                "ops": len(self.replica.log),
                                "members": sorted(self.replica.members),
                            },
                        )
                if route == "/state":
                    with self.lock:
                        data = self.replica.export_state()
                    return 200, data, "application/octet-stream"
            else:
                if route == "/doc":
                    return self._forward("GET", "/doc", None, carrier)
            raise HTTPError(404, f"unknown route {route}")

        if method == "POST":
            if self.role == "replica":
                if route == "/edit":
                    return self._handle_edit(body, carrier)
                if route == "/gossip":
                    return self._handle_gossip(body, carrier)
                if route == "/gc":
                    with self.lock:
                        removed = self.replica.gc()
                        text_len = len(self.replica.text())
                    self.m_gc.labels(self.name).inc(removed)
                    self._update_gauges()
                    log_event("info", "gc", removed=removed, chars=text_len)
                    return self._json(200, {"ok": True, "removed": removed, "chars": text_len, "node": self.name})
            else:
                if route == "/edit":
                    return self._forward("POST", "/edit", body, carrier)
            raise HTTPError(404, f"unknown route {route}")

        raise HTTPError(405, f"method {method} not allowed")

    def _catch_up_editor(self):
        """Recover the full operation history in editor mode."""

        deadline = time.monotonic() + float(
            os.environ.get("CATCHUP_SECONDS", "20")
        )

        while (
            time.monotonic() < deadline
            and not self._stop.is_set()
        ):
            recovered = False

            for peer in self.peers:
                try:
                    status, body = http_request(
                        "GET",
                        peer + "/operations",
                        timeout=self.timeout,
                    )

                    if status != 200:
                        continue

                    operations = decode_sync_request(body)

                    if not operations:
                        continue

                    with self.lock:
                        check_conflicts(
                            self.replica.log,
                            operations,
                        )

                        for op in operations:
                            self.replica.apply(op)

                    recovered = True

                except Exception as exc:
                    log_event(
                        "warning",
                        "editor_recovery_failed",
                        peer=peer,
                        error=str(exc),
                    )

            if recovered:
                self._update_gauges()

                log_event(
                    "info",
                    "editor_history_restored",
                    node=self.name,
                )

                return

            self._stop.wait(0.3)


    def _cluster_status(self):
        """Collect live health and convergence data."""

        def inspect(peer):
            name = peer.split("://")[-1].split(":")[0]

            started = time.perf_counter()

            try:
                status, body = http_request(
                    "GET",
                    peer + "/doc",
                    timeout=2.0,
                )

                if status != 200:
                    raise RuntimeError(
                        f"HTTP status {status}"
                    )

                info = json.loads(body)

                text_hash = hashlib.sha256(
                    info["text"].encode("utf-8")
                ).hexdigest()

                runs_hash = hashlib.sha256(
                    json.dumps(
                        info["runs"],
                        sort_keys=True,
                        ensure_ascii=False,
                    ).encode("utf-8")
                ).hexdigest()

                return {
                    "node": info.get("node", name),
                    "region": info.get("region"),
                    "available": True,
                    "chars": info.get("chars", 0),
                    "operations": info.get("ops", 0),
                    "latencyMs": round(
                        (time.perf_counter() - started)
                        * 1000,
                        2,
                    ),
                    "textHash": text_hash,
                    "runsHash": runs_hash,
                }

            except Exception as exc:
                return {
                    "node": name,
                    "region": None,
                    "available": False,
                    "chars": None,
                    "operations": None,
                    "latencyMs": None,
                    "error": str(exc),
                }

        with ThreadPoolExecutor(
            max_workers=max(1, len(self.peers))
        ) as pool:
            nodes = list(
                pool.map(inspect, self.peers)
            )

        available = [
            node for node in nodes
            if node["available"]
        ]

        text_states = {
            node["textHash"]
            for node in available
        }

        rich_states = {
            node["runsHash"]
            for node in available
        }

        converged = (
            len(nodes) > 0
            and len(available) == len(nodes)
            and len(text_states) == 1
            and len(rich_states) == 1
        )

        return self._json(
            200,
            {
                "ok": True,
                "gateway": self.name,
                "total": len(nodes),
                "available": len(available),
                "uniqueTextStates": len(text_states),
                "uniqueRichStates": len(rich_states),
                "converged": converged,
                "nodes": nodes,
                "checkedAt": datetime.now(
                    timezone.utc
                ).isoformat(),
            },
        )


    def _handle_sync(self, body, carrier):
        """Merge browser operations and return known operations."""

        try:
            incoming, known_ids = decode_sync_exchange(body)

            with self.lock:
                rep = self.replica

                check_conflicts(
                    rep.log,
                    incoming,
                )

                start = len(rep.log)

                for op in incoming:
                    rep.apply(op)

                new_ops = list(rep.log[start:])

                known_ops, missing_ids = select_sync_delta(
                    rep.log,
                    known_ids,
                )

                text = rep.text()

                runs = [
                    [run, list(attrs)]
                    for run, attrs in rep.runs()
                ]

        except (ValueError, TypeError, KeyError) as exc:
            raise HTTPError(
                400,
                f"Invalid sync request: {exc}",
            ) from exc

        self._update_gauges()

        if new_ops:
            self.broadcast(
                start,
                new_ops,
                carrier,
            )

        return self._json(
            200,
            {
                "ok": True,
                "node": self.name,
                "region": self.region,
                "received": len(incoming),
                "applied": len(new_ops),
                "operations": known_ops,
                "missing_ids": missing_ids,
                "text": text,
                "runs": runs,
            },
        )


    def _handle_edit(self, body: bytes, carrier: dict[str, str]) -> tuple[int, bytes, str]:
        try:
            req = json.loads(body or b"{}")
        except json.JSONDecodeError as exc:
            raise HTTPError(400, f"invalid json: {exc}") from exc
        action = req.get("action")
        try:
            with self.lock:
                rep = self.replica
                start = len(rep.log)
                if action == "append":
                    rep.append(str(req["char"]))
                elif action == "insert":
                    rep.insert(int(req["index"]), str(req["char"]))
                elif action == "delete":
                    end = req.get("end")
                    rep.delete(int(req["index"]), int(end) if end is not None else None)
                elif action == "format":
                    rep.set_format(int(req["start"]), int(req["end"]), str(req["attr"]), bool(req["value"]))
                elif action == "undo":
                    rep.undo()
                else:
                    raise HTTPError(400, f"unknown action {action!r}")
                new_ops = list(rep.log[start:])
                text = rep.text()
                runs = [[run, list(attrs)] for run, attrs in rep.runs()]
                clock = rep.clock
        except (KeyError, TypeError, ValueError) as exc:
            raise HTTPError(400, f"bad edit request: {exc}") from exc
        except IndexError as exc:
            raise HTTPError(400, str(exc)) from exc
        self._update_gauges()
        log_event("info", "edit", action=action, ops=len(new_ops), chars=len(text), clock=clock)
        self.broadcast(start, new_ops, carrier)
        return self._json(200, {"ok": True, "node": self.name, "region": self.region, "text": text, "runs": runs, "ops": len(new_ops)})

    def _handle_gossip(self, body: bytes, carrier: dict[str, str]) -> tuple[int, bytes, str]:
        try:
            msg = json.loads(body or b"{}")
        except json.JSONDecodeError as exc:
            raise HTTPError(400, f"invalid json: {exc}") from exc
        if not isinstance(msg, dict):
            raise HTTPError(400, "Invalid gossip message")

        editor_mode = os.environ.get("EDITOR_SYNC") == "1"

        ops = msg.get("ops") or []

        if editor_mode:
            try:
                ops = validate_operations(
                    msg.get("ops", [])
                )
            except (ValueError, TypeError, KeyError) as exc:
                raise HTTPError(
                    400,
                    f"Invalid gossip operations: {exc}",
                ) from exc

        vectors = msg.get("vectors") or {}

        if not isinstance(vectors, dict):
            raise HTTPError(400, "Invalid gossip vectors")
        sender = msg.get("from")
        resync = False
        instance = carrier.get("x-instance-id")
        if sender and instance and self.peer_instances.get(sender) != instance:
            self.peer_instances[sender] = instance
            resync = True
            from_url = (msg.get("from_url") or "").rstrip("/")
            if from_url in self.sent:
                # The peer restarted: push our whole log to it.
                with self.sent_lock:
                    self.sent[from_url] = 0
            log_event("info", "peer_restarted", sender=sender)
        applied = 0
        with self.lock:
            if editor_mode:
                try:
                    check_conflicts(
                        self.replica.log,
                        ops,
                    )
                except (ValueError, TypeError, KeyError) as exc:
                    raise HTTPError(
                        400,
                        f"Gossip validation failed: {exc}",
                    ) from exc

            for op in ops:
                before = len(self.replica.log)
                self.replica.apply(op)
                if len(self.replica.log) > before:
                    applied += 1
            self.replica.merge_vectors(vectors)
            reply_vectors = {member: dict(vec) for member, vec in self.replica.vectors.items()}
        self._update_gauges()
        if ops:
            log_event("info", "gossip_received", sender=sender, ops=len(ops), applied=applied)
        return self._json(200, {"ok": True, "applied": applied, "vectors": reply_vectors, "resync": resync})

    def _forward(self, method: str, path: str, body: bytes | None, carrier: dict[str, str]) -> tuple[int, bytes, str]:
        if not self.peers:
            raise HTTPError(503, "no replicas configured")
        # Sticky routing: a client session always lands on the same replica
        # (so its sequential edits stay ordered); other peers are failover.
        session = carrier.get("x-session-id", "")
        start = int(hashlib.sha1(session.encode()).hexdigest(), 16) % len(self.peers) if session else 0
        order = [self.peers[(start + i) % len(self.peers)] for i in range(len(self.peers))]
        last_error: Exception | None = None
        for peer in order:
            headers = dict(carrier)
            with self.tracer.start_as_current_span(f"proxy {method} {path}", kind=SpanKind.CLIENT) as span:
                span.set_attribute("service.name", self.name)
                span.set_attribute("peer", peer)
                PROPAGATOR.inject(headers)
                try:
                    status, data = http_request(method, peer + path, body if method == "POST" else None, headers=headers, timeout=self.gateway_timeout)
                    if status >= 500:
                        raise RuntimeError(f"upstream status {status}")
                    return status, data, "application/json"
                except Exception as exc:
                    last_error = exc
                    span.record_exception(exc)
                    span.set_status(Status(StatusCode.ERROR))
                    log_event("warning", "upstream_failed", peer=peer, error=str(exc))
        raise HTTPError(503, f"all replicas unavailable: {last_error}")


# ---------------------------------------------------------------------- HTTP
def make_handler(node: Node):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt: str, *args: Any) -> None:  # structured logs only
            return None

        def _serve(self, method: str) -> None:
            start = time.perf_counter()
            route = self.path.split("?", 1)[0]
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length) if length else b""
            carrier = {k.lower(): v for k, v in self.headers.items()}
            parent = PROPAGATOR.extract(carrier=carrier)
            with node.tracer.start_as_current_span(
                f"{method} {route}", context=parent, kind=SpanKind.SERVER
            ) as span:
                span.set_attribute("service.name", node.name)
                span.set_attribute("http.method", method)
                span.set_attribute("http.route", route)
                span.set_attribute("node.name", node.name)
                span.set_attribute("region", node.region)
                try:
                    status, payload, ctype = node.dispatch(method, route, body, carrier)
                except HTTPError as exc:
                    status, payload, ctype = node._json(exc.status, {"ok": False, "error": str(exc)})
                except Exception as exc:  # pragma: no cover - defensive
                    status, payload, ctype = node._json(500, {"ok": False, "error": f"internal: {exc}"})
                    span.record_exception(exc)
                    log_event("error", "unhandled_error", route=route, error=str(exc))
                span.set_attribute("http.status_code", status)
                if status >= 500:
                    span.set_status(Status(StatusCode.ERROR))
                duration = time.perf_counter() - start
                node.m_requests.labels(node.name, method, route, str(status)).inc()
                node.m_duration.labels(node.name, route).observe(duration)
                log_event("info", "http_request", method=method, route=route, status=status, duration_ms=round(duration * 1000, 3))
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def do_GET(self) -> None:
            self._serve("GET")

        def do_POST(self) -> None:
            self._serve("POST")

    return Handler


def build_node() -> tuple[Node, ThreadingHTTPServer]:
    role = os.environ.get("ROLE", "replica").lower()
    name = os.environ.get("NODE_NAME") or f"{role}-{os.getpid()}"
    region = os.environ.get("REGION", "region-a")
    port = int(os.environ.get("PORT", "8000"))
    peers = [p.strip().rstrip("/") for p in os.environ.get("PEERS", "").split(",") if p.strip()]
    os.environ["NODE_NAME"] = name
    setup_tracing(name, region)
    registry = CollectorRegistry()
    node = Node(name, role, region, peers, registry)
    server = ThreadingHTTPServer(("0.0.0.0", port), make_handler(node))
    server.daemon_threads = True
    return node, server


def main() -> None:
    node, server = build_node()
    node.start()
    log_event("info", "server_start", port=server.server_address[1], role=node.role, region=node.region, peers=node.peers)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        node.stop()
        server.server_close()


if __name__ == "__main__":
    main()
