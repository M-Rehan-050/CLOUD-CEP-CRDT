"""Compact binary state codec for :class:`crdt.sequence.Replica`.

Layout (before optional zlib compression, magic prefix ``CRGA1``):
  replica-id table, node records (lamport delta, replica index, origin
  back-distance, flags, char, deleted timestamp, format registers), version
  vectors. Varints keep ids small; zlib handles residual repetition.
"""
from __future__ import annotations

import zlib
from typing import Any

from .sequence import Id, Replica, _Node  # noqa: F401  (Any re-exported for typing)

MAGIC = b"CRGA1"


def _uvarint(n: int) -> bytes:
    if n < 0:
        raise ValueError("uvarint requires non-negative value")
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def _svarint(n: int) -> bytes:
    return _uvarint(n * 2 if n >= 0 else -n * 2 - 1)


class _Reader:
    __slots__ = ("data", "pos")

    def __init__(self, data: bytes) -> None:
        self.data = data
        self.pos = 0

    def uvarint(self) -> int:
        shift = 0
        value = 0
        data = self.data
        while True:
            b = data[self.pos]
            self.pos += 1
            value |= (b & 0x7F) << shift
            if not b & 0x80:
                return value
            shift += 7

    def svarint(self) -> int:
        z = self.uvarint()
        return z // 2 if z % 2 == 0 else -(z // 2) - 1

    def byte(self) -> int:
        b = self.data[self.pos]
        self.pos += 1
        return b

    def text(self) -> str:
        n = self.uvarint()
        out = self.data[self.pos : self.pos + n].decode("utf-8")
        self.pos += n
        return out


def _text(s: str) -> bytes:
    raw = s.encode("utf-8")
    return _uvarint(len(raw)) + raw


def encode_state(replica: Replica, compress: bool = True) -> bytes:
    nodes = sorted(replica._nodes.values(), key=lambda n: n.id)
    index = {n.id: i for i, n in enumerate(nodes)}
    names = sorted(
        {n.id[1] for n in nodes}
        | {r for vec in replica.vectors.values() for r in vec}
        | set(replica.vectors)
    )
    ridx = {name: i for i, name in enumerate(names)}

    buf = bytearray()
    buf += _uvarint(len(names))
    for name in names:
        buf += _text(name)

    buf += _uvarint(len(nodes))
    prev_lamport = 0
    i = 0
    total = len(nodes)
    while i < total:
        node = nodes[i]
        # Run-length encode consecutive sequential typing by one replica:
        # same replica, lamport +1, origin = previous node, no marks/deletes.
        run = 1
        if not node.deleted and node.deleted_ts is None and not node.formats:
            while i + run < total:
                nxt = nodes[i + run]
                if (
                    nxt.id[1] == node.id[1]
                    and nxt.id[0] == node.id[0] + run
                    and nxt.origin == nodes[i + run - 1].id
                    and not nxt.deleted
                    and nxt.deleted_ts is None
                    and not nxt.formats
                ):
                    run += 1
                else:
                    break
        buf += _uvarint(node.id[0] - prev_lamport)
        buf += _uvarint(ridx[node.id[1]])
        buf += _uvarint(0 if node.origin is None else i - index[node.origin])
        flags = (
            (1 if node.deleted else 0)
            | (2 if node.deleted_ts is not None else 0)
            | (4 if node.formats else 0)
            | (8 if run > 1 else 0)
        )
        buf.append(flags)
        if run > 1:
            buf += _uvarint(run)
            buf += _text("".join(n.char for n in nodes[i : i + run]))
            prev_lamport = node.id[0] + run - 1
            i += run
            continue
        buf += _text(node.char)
        if node.deleted_ts is not None:
            buf += _svarint(node.deleted_ts[0] - node.id[0])
            buf += _uvarint(ridx[node.deleted_ts[1]])
        if node.formats:
            buf += _uvarint(len(node.formats))
            for attr, (value, ts) in sorted(node.formats.items()):
                buf += _text(attr)
                buf.append(1 if value else 0)
                buf += _svarint(ts[0] - node.id[0])
                buf += _uvarint(ridx[ts[1]])
        prev_lamport = node.id[0]
        i += 1

    members = sorted(replica.vectors)
    buf += _uvarint(len(members))
    for member in members:
        buf += _uvarint(ridx[member])
        vec = replica.vectors[member]
        buf += _uvarint(len(vec))
        for replica_id, lamport in sorted(vec.items()):
            buf += _uvarint(ridx[replica_id])
            buf += _uvarint(lamport)

    payload = bytes(buf)
    if compress:
        return MAGIC + zlib.compress(payload, 9)
    return payload


def decode_state(replica_id: str, data: bytes) -> Replica:
    payload = zlib.decompress(data[len(MAGIC) :]) if data.startswith(MAGIC) else data
    rd = _Reader(payload)
    names = [rd.text() for _ in range(rd.uvarint())]

    replica = Replica(replica_id)
    nodes: list[_Node] = []
    total_nodes = rd.uvarint()
    prev_lamport = 0
    while len(nodes) < total_nodes:
        lamport = prev_lamport + rd.uvarint()
        prev_lamport = lamport
        replica_name = names[rd.uvarint()]
        node_id: Id = (lamport, replica_name)
        origin_dist = rd.uvarint()
        flags = rd.byte()
        if flags & 8:
            run_len = rd.uvarint()
            chars = rd.text()
            if len(chars) != run_len:
                raise ValueError("corrupt state: run length mismatch")
            origin = None if origin_dist == 0 else nodes[len(nodes) - origin_dist].id
            for k, ch in enumerate(chars):
                run_id: Id = (lamport + k, replica_name)
                if k:
                    origin = (lamport + k - 1, replica_name)
                node = _Node(run_id, origin, ch)
                nodes.append(node)
                replica._nodes[run_id] = node
            prev_lamport = lamport + run_len - 1
            if prev_lamport > replica.clock:
                replica.clock = prev_lamport
            continue
        origin = None if origin_dist == 0 else nodes[len(nodes) - origin_dist].id
        char = rd.text()
        deleted_ts = None
        if flags & 2:
            deleted_ts = (lamport + rd.svarint(), names[rd.uvarint()])
        formats: dict[str, tuple[bool, Id]] = {}
        if flags & 4:
            for _ in range(rd.uvarint()):
                attr = rd.text()
                value = bool(rd.byte())
                ts = (lamport + rd.svarint(), names[rd.uvarint()])
                formats[attr] = (value, ts)
        node = _Node(node_id, origin, char, bool(flags & 1), deleted_ts, formats)
        nodes.append(node)
        replica._nodes[node_id] = node
        if lamport > replica.clock:
            replica.clock = lamport

    vectors: dict[str, dict[str, int]] = {}
    for _ in range(rd.uvarint()):
        member = names[rd.uvarint()]
        vec: dict[str, int] = {}
        for _ in range(rd.uvarint()):
            replica_name = names[rd.uvarint()]
            lamport = rd.uvarint()
            vec[replica_name] = lamport
        vectors[member] = vec
    vectors.setdefault(replica_id, {})
    replica.vectors = vectors
    replica.seen = vectors[replica_id]
    return replica
