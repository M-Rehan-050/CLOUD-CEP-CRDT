"""Sequence CRDT for offline collaborative rich-text editing.

Built from scratch: RGA-style replicated growable array, LWW rich-text marks,
per-user undo. Uses logical (Lamport) clocks only, so wall-clock skew between
replicas cannot affect convergence.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

Id = tuple[int, str]
FormatValue = tuple[bool, Id]


def _as_id(value: Any) -> Id | None:
    """Accept ids as tuples or JSON lists; return a hashable tuple id."""
    if value is None:
        return None
    return (int(value[0]), str(value[1]))


def _normalize(op: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of an op with ids as tuples (safe for JSON round-trips)."""
    out = dict(op)
    out["id"] = _as_id(out["id"])
    if "origin" in out:
        out["origin"] = _as_id(out["origin"])
    if "target" in out:
        out["target"] = _as_id(out["target"])
    return out


@dataclass(slots=True)
class _Node:
    id: Id
    origin: Id | None
    char: str
    deleted: bool = False
    deleted_ts: Id | None = None
    formats: dict[str, FormatValue] = field(default_factory=dict)


class Replica:
    """One replica of a collaborative document (one user's editor instance).

    Ordering rule (RGA): every inserted character has a unique id
    ``(lamport, replica_id)`` and an ``origin`` (the visible character it was
    typed after, or ``None`` for start of document). Document order is a
    pre-order walk of the origin tree, with siblings sorted by descending id.
    Because the tree and sort keys depend only on the set of applied ops,
    replicas that have seen the same ops render the same document regardless
    of delivery order or duplicate delivery.
    """

    def __init__(self, replica_id: str) -> None:
        self.replica_id = replica_id
        self.clock = 0
        self.log: list[dict[str, Any]] = []
        # Version vectors: vectors[M] is the latest version vector known for
        # member M; vectors[self.replica_id] is this replica's own vector.
        self.seen: dict[str, int] = {}
        self.vectors: dict[str, dict[str, int]] = {replica_id: self.seen}
        self._seen: set[Id] = set()
        self._nodes: dict[Id, _Node] = {}
        self._pending: list[dict[str, Any]] = []
        self._order: list[_Node] | None = None
        self._visible: list[Id] | None = None
        self._tail: Id | None = None
        self._tail_dirty = False
        self._undo: list[list[tuple[Any, ...]]] = []

    # ------------------------------------------------------------------ read
    def _ordered(self) -> list[_Node]:
        if self._order is None:
            kids: dict[Id | None, list[_Node]] = {}
            for node in self._nodes.values():
                kids.setdefault(node.origin, []).append(node)
            for lst in kids.values():
                lst.sort(key=lambda n: n.id, reverse=True)  # descending = doc order
            out: list[_Node] = []
            stack = list(reversed(kids.get(None, [])))  # highest id pops first
            while stack:
                node = stack.pop()
                out.append(node)
                children = kids.get(node.id)
                if children:
                    stack.extend(reversed(children))
            self._order = out
        return self._order

    def visible_ids(self) -> list[Id]:
        if self._visible is None:
            self._visible = [n.id for n in self._ordered() if not n.deleted]
        return self._visible

    def text(self) -> str:
        return "".join(self._nodes[i].char for i in self.visible_ids())

    def runs(self) -> list[tuple[str, tuple[str, ...]]]:
        """Rich-text view: list of (run_text, active_format_names)."""
        out: list[tuple[str, tuple[str, ...]]] = []
        for i in self.visible_ids():
            node = self._nodes[i]
            attrs = tuple(sorted(a for a, (on, _) in node.formats.items() if on))
            if out and out[-1][1] == attrs:
                out[-1] = (out[-1][0] + node.char, attrs)
            else:
                out.append((node.char, attrs))
        return out

    def snapshot(self) -> tuple[Any, ...]:
        """Full canonical state for convergence checks."""
        nodes = tuple(
            (
                n.id,
                n.origin,
                n.char,
                n.deleted,
                n.deleted_ts,
                tuple(sorted(n.formats.items())),
            )
            for n in sorted(self._nodes.values(), key=lambda n: n.id)
        )
        return (tuple(self._ordered_ids()), self.text(), tuple(self.runs()), nodes)

    def _ordered_ids(self) -> list[Id]:
        return [n.id for n in self._ordered()]

    # ----------------------------------------------------------- local edits
    def _next_id(self) -> Id:
        self.clock += 1
        return (self.clock, self.replica_id)

    def _observe(self, ts: Id) -> None:
        if ts[0] > self.clock:
            self.clock = ts[0]
        replica = ts[1]
        if ts[0] > self.seen.get(replica, 0):
            self.seen[replica] = ts[0]
        vec = self.vectors.setdefault(replica, {})
        if ts[0] > vec.get(replica, 0):
            vec[replica] = ts[0]

    def _emit(self, op: dict[str, Any]) -> dict[str, Any]:
        op = _normalize(op)
        self._seen.add(op["id"])
        self.log.append(op)
        self._observe(op["id"])
        self._apply(op)
        return op

    def add_member(self, replica_id: str) -> None:
        """Register a replica that must acknowledge deletes before GC."""
        self.vectors.setdefault(replica_id, {})

    @property
    def members(self) -> set[str]:
        return set(self.vectors)

    def insert(self, index: int, char: str) -> Id:
        """Type ``char`` at visible position ``index`` (0..len(text))."""
        _check_char(char)
        vis = self.visible_ids()
        if not 0 <= index <= len(vis):
            raise IndexError(f"insert index {index} out of range 0..{len(vis)}")
        origin = None if index == 0 else vis[index - 1]
        op_id = self._next_id()
        self._emit({"op": "insert", "id": op_id, "origin": origin, "char": char})
        self._undo.append([("set_deleted", op_id, True)])
        return op_id

    def append(self, char: str) -> Id:
        """Fast path for typing at the end of the document (offline typing)."""
        _check_char(char)
        if self._tail_dirty or self._tail is None:
            vis = self.visible_ids()
            self._tail = vis[-1] if vis else None
            self._tail_dirty = False
        op_id = self._next_id()
        self._emit({"op": "insert", "id": op_id, "origin": self._tail, "char": char})
        self._tail = op_id
        self._tail_dirty = False
        self._undo.append([("set_deleted", op_id, True)])
        return op_id

    def delete(self, index: int, end: int | None = None) -> None:
        """Tombstone visible characters in ``[index, end)`` as one undo step."""
        vis = self.visible_ids()
        if end is None:
            end = index + 1
        if not (0 <= index < len(vis) and index < end <= len(vis)):
            raise IndexError(f"delete range {index}..{end} out of bounds")
        group: list[tuple[Any, ...]] = []
        for target in vis[index:end]:
            node = self._nodes[target]
            attrs = tuple(
                sorted(attr for attr, (on, _) in node.formats.items() if on)
            )
            self._emit(
                {
                    "op": "set_deleted",
                    "id": self._next_id(),
                    "target": target,
                    "value": True,
                }
            )
            # ponytail: undo restores by inserting a fresh node instead of
            # undelete, because GC may have collected the old tombstone by then.
            group.append(("restore", target, node.origin, node.char, attrs))
        self._undo.append(group)

    def set_format(self, start: int, end: int, attr: str, value: bool) -> None:
        """LWW formatting mark over visible range ``[start, end)``."""
        vis = self.visible_ids()
        if not (0 <= start < end <= len(vis)):
            raise IndexError(f"format range {start}..{end} out of bounds")
        group: list[tuple[Any, ...]] = []
        for target in vis[start:end]:
            old, _ = self._nodes[target].formats.get(attr, (False, None))
            self._emit(
                {
                    "op": "format",
                    "id": self._next_id(),
                    "target": target,
                    "attr": attr,
                    "value": bool(value),
                }
            )
            group.append(("format", target, attr, old))
        self._undo.append(group)

    def undo(self) -> list[dict[str, Any]]:
        """Undo this user's most recent local action; emits new ops to sync."""
        if not self._undo:
            return []
        group = self._undo.pop()
        emitted: list[dict[str, Any]] = []
        for action in reversed(group):
            if action[0] == "restore":
                _, target, origin, char, attrs = action
                if target not in self._nodes:
                    continue  # collected tombstone: nothing left to restore
                insert = self._emit(
                    {
                        "op": "insert",
                        "id": self._next_id(),
                        "origin": origin,
                        "char": char,
                    }
                )
                emitted.append(insert)
                for attr in attrs:
                    emitted.append(
                        self._emit(
                            {
                                "op": "format",
                                "id": self._next_id(),
                                "target": insert["id"],
                                "attr": attr,
                                "value": True,
                            }
                        )
                    )
            elif action[0] == "set_deleted":
                _, target, value = action
                emitted.append(
                    self._emit(
                        {
                            "op": "set_deleted",
                            "id": self._next_id(),
                            "target": target,
                            "value": value,
                        }
                    )
                )
            else:
                _, target, attr, value = action
                emitted.append(
                    self._emit(
                        {
                            "op": "format",
                            "id": self._next_id(),
                            "target": target,
                            "attr": attr,
                            "value": value,
                        }
                    )
                )
        return emitted

    # ------------------------------------------------------- remote / merge
    def apply(self, op: dict[str, Any]) -> None:
        """Apply one remote op. Idempotent; out-of-order safe (orphans wait)."""
        op = _normalize(op)
        if op["id"] in self._seen:
            return
        self._seen.add(op["id"])
        self.log.append(op)
        self._observe(op["id"])
        if not self._apply(op):
            self._pending.append(op)
        else:
            self._drain()

    def merge_vectors(self, vectors: dict[str, dict[str, int]]) -> None:
        """Merge version vectors learned from another replica."""
        for member, vec in vectors.items():
            mine = self.vectors.setdefault(member, {})
            for replica, lamport in vec.items():
                if lamport > mine.get(replica, 0):
                    mine[replica] = lamport
        self.vectors[self.replica_id] = self.seen

    def merge(self, other: "Replica") -> None:
        """Pull every op known to ``other`` (gossip sync)."""
        self.merge_vectors(other.vectors)
        for op in other.log:
            self.apply(op)
        self.vectors[self.replica_id] = self.seen

    # ------------------------------------------------------------ GC / state
    def stable(self, ts: Id) -> bool:
        """True when it is safe to collect a tombstone whose delete is ``ts``.

        Two conditions are required:
        1. Every known member's version vector covers ``ts`` (all members have
           seen the delete).
        2. This replica has received every op that any member is known to have
           seen (``self.seen`` dominates every known vector). Otherwise a
           member's earlier insert that still references the tombstone as its
           origin may be in flight, and collecting the tombstone would orphan
           that insert forever.
        """
        for member in self.vectors:
            if self.vectors[member].get(ts[1], 0) < ts[0]:
                return False
        for vec in self.vectors.values():
            for replica, lamport in vec.items():
                if self.seen.get(replica, 0) < lamport:
                    return False
        return True

    def gc(self) -> int:
        """Drop tombstones that are causally stable (seen by every member).

        A stable tombstone is deleted only when it has no remaining children
        in the origin tree, so surviving nodes never reference a missing
        origin. Unstable tombstones (e.g. a member offline for days) are kept.
        Undo entries that point at collected tombstones are discarded.
        """
        children: dict[Id | None, int] = {}
        for node in self._nodes.values():
            children[node.origin] = children.get(node.origin, 0) + 1
        stable = {
            nid
            for nid, node in self._nodes.items()
            if node.deleted and node.deleted_ts is not None and self.stable(node.deleted_ts)
        }
        stack = [nid for nid in stable if children.get(nid, 0) == 0]
        removed: set[Id] = set()
        while stack:
            nid = stack.pop()
            node = self._nodes.get(nid)
            if node is None or nid in removed or nid not in stable:
                continue
            if children.get(nid, 0) != 0:
                continue
            origin = node.origin
            del self._nodes[nid]
            removed.add(nid)
            if origin is not None:
                children[origin] = children.get(origin, 0) - 1
                if origin in stable and children[origin] == 0:
                    stack.append(origin)
        if removed:
            self._order = None
            self._visible = None
            self._tail_dirty = True
            kept_groups = []
            for group in self._undo:
                kept = [action for action in group if action[1] not in removed]
                if kept:
                    kept_groups.append(kept)
            self._undo = kept_groups
        return len(removed)

    def export_state(self, compress: bool = True) -> bytes:
        """Compact binary state snapshot (optionally zlib-compressed)."""
        from . import codec

        return codec.encode_state(self, compress=compress)

    @classmethod
    def from_state(cls, replica_id: str, data: bytes) -> "Replica":
        """Restore a replica from :meth:`export_state` output."""
        from . import codec

        return codec.decode_state(replica_id, data)

    def _drain(self) -> None:
        while self._pending:
            waiting: list[dict[str, Any]] = []
            progressed = False
            for op in self._pending:
                if self._apply(op):
                    progressed = True
                else:
                    waiting.append(op)
            self._pending = waiting
            if not progressed:
                return

    def _apply(self, op: dict[str, Any]) -> bool:
        kind = op["op"]
        if kind == "insert":
            if op["id"] in self._nodes:
                return True
            origin = op["origin"]
            if origin is not None and origin not in self._nodes:
                return False
            node = _Node(op["id"], origin, op["char"])
            self._nodes[op["id"]] = node
            self._order = None
            self._visible = None
            self._tail_dirty = True
            return True

        target = op["target"]
        node = self._nodes.get(target)
        if node is None:
            return False
        if kind == "set_deleted":
            if node.deleted_ts is None or op["id"] > node.deleted_ts:
                node.deleted = bool(op["value"])
                node.deleted_ts = op["id"]
                self._visible = None
                self._tail_dirty = True
        elif kind == "format":
            current = node.formats.get(op["attr"])
            if current is None or op["id"] > current[1]:
                node.formats[op["attr"]] = (bool(op["value"]), op["id"])
        else:
            raise ValueError(f"unknown op type: {kind!r}")
        return True


def _check_char(char: str) -> None:
    if not isinstance(char, str) or len(char) != 1:
        raise ValueError("char must be a single character")
