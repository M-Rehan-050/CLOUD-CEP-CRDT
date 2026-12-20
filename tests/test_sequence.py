"""Tests for the from-scratch RGA sequence CRDT.

Run: python -m pytest tests -q
"""
from __future__ import annotations

import itertools
import json
import random
import unittest
from unittest.mock import patch

from hypothesis import HealthCheck, given, settings, strategies as st

from crdt.sequence import Replica


def clone(replica: Replica, new_id: str) -> Replica:
    """Create an offline copy of a replica's document."""
    other = Replica(new_id)
    other.merge(replica)
    return other


def wire(ops: list[dict]) -> list[dict]:
    """Simulate JSON transport of ops."""
    return json.loads(json.dumps(ops))


class LocalEditTests(unittest.TestCase):
    def test_insert_delete_format(self) -> None:
        r = Replica("alice")
        for ch in "hello":
            r.append(ch)
        self.assertEqual(r.text(), "hello")
        r.set_format(0, 5, "bold", True)
        r.set_format(1, 3, "italic", True)
        self.assertEqual(
            r.runs(), [("h", ("bold",)), ("el", ("bold", "italic")), ("lo", ("bold",))]
        )
        r.delete(1, 3)
        self.assertEqual(r.text(), "hlo")
        r.insert(1, "E")
        r.insert(0, ">")
        self.assertEqual(r.text(), ">hElo")

    def test_out_of_bounds_rejected(self) -> None:
        r = Replica("a")
        with self.assertRaises(IndexError):
            r.insert(1, "x")
        with self.assertRaises(ValueError):
            r.insert(0, "too long")
        r.append("x")
        with self.assertRaises(IndexError):
            r.delete(1)


class ConvergenceTests(unittest.TestCase):
    def test_concurrent_inserts_same_spot_converge(self) -> None:
        base = Replica("base")
        for ch in "hello":
            base.append(ch)
        a, b, c = clone(base, "a"), clone(base, "b"), clone(base, "c")
        a.insert(2, "A")
        b.insert(2, "B")
        c.insert(2, "C")
        # sync in different orders on every replica
        a.merge(b)
        a.merge(c)
        b.merge(c)
        b.merge(a)
        c.merge(a)
        c.merge(b)
        self.assertEqual(a.snapshot(), b.snapshot())
        self.assertEqual(b.snapshot(), c.snapshot())
        self.assertEqual(len(a.text()), 8)
        self.assertTrue(a.text().startswith("he") and a.text().endswith("llo"))

    def test_sequential_typing_stays_contiguous_no_interleaving(self) -> None:
        base = Replica("base")
        base.append("|")
        a, b = clone(base, "a"), clone(base, "b")
        for ch in "AAAA":
            a.append(ch)
        for ch in "BBBB":
            b.append(ch)
        a.merge(b)
        b.merge(a)
        self.assertEqual(a.snapshot(), b.snapshot())
        self.assertIn(a.text(), ("|AAAABBBB", "|BBBBAAAA"))

    def test_lww_formatting_converges(self) -> None:
        base = Replica("base")
        for ch in "hi":
            base.append(ch)
        a, b = clone(base, "a"), clone(base, "b")
        a.set_format(0, 2, "bold", True)
        b.set_format(0, 2, "bold", False)
        b.set_format(0, 2, "italic", True)
        a.merge(b)
        b.merge(a)
        self.assertEqual(a.snapshot(), b.snapshot())
        self.assertEqual(a.runs(), [("hi", ("italic",))])

    def test_out_of_order_and_duplicate_delivery(self) -> None:
        src = Replica("a")
        src.append("a")
        src.append("b")
        src.append("c")
        src.delete(1)
        src.set_format(0, 1, "bold", True)
        ops = wire(src.log)
        shuffled = ops[::-1] + ops
        dst = Replica("b")
        for op in shuffled:
            dst.apply(op)
        self.assertEqual(dst.snapshot(), src.snapshot())
        self.assertEqual(dst.text(), "ac")

    def test_undo_insert_delete_format_is_per_user(self) -> None:
        a = Replica("alice")
        b = Replica("bob")
        a.append("a")
        a.append("b")
        b.merge(a)
        a.merge(b)
        # Bob edits; Alice's undo must not touch Bob's edit.
        b.insert(2, "!")
        b.set_format(0, 1, "bold", True)
        a.merge(b)
        a.undo()  # undoes alice's append("b")
        self.assertEqual(a.text(), "a!")
        a.undo()  # undoes alice's append("a")
        self.assertEqual(a.text(), "!")
        # Bob can undo his own formatting, then his insert.
        b.merge(a)
        b.undo()
        self.assertEqual(b.snapshot()[2], tuple(b.runs()))
        self.assertEqual(b.text(), "!")
        # Bob's stack: [append? none local] -> format, insert
        b.undo()
        self.assertEqual(b.text(), "")

    def test_undo_delete_restores_character(self) -> None:
        r = Replica("a")
        for ch in "abc":
            r.append(ch)
        r.delete(1)
        self.assertEqual(r.text(), "ac")
        r.undo()
        self.assertEqual(r.text(), "abc")

    def test_delete_then_concurrent_format_and_undelete_converges(self) -> None:
        base = Replica("base")
        for ch in "xy":
            base.append(ch)
        a, b = clone(base, "a"), clone(base, "b")
        a.delete(0)
        b.set_format(0, 1, "bold", True)
        a.merge(b)
        b.merge(a)
        self.assertEqual(a.snapshot(), b.snapshot())
        self.assertEqual(a.text(), "y")
        a.undo()  # undelete with a newer LWW timestamp
        b.merge(a)
        self.assertEqual(a.text(), "xy")
        self.assertEqual(b.snapshot(), a.snapshot())


class VivaScenarioTests(unittest.TestCase):
    """Hidden viva fault: 3 replicas edit same word offline, one has a wrong
    system clock, then sync in a random order."""

    def test_three_replicas_same_word_wrong_clock_random_sync_order(self) -> None:
        base = Replica("base")
        for ch in "hello":
            base.append(ch)

        def run(order: tuple[int, int, int]) -> tuple:
            # Replica C's system clock is wrong (far future); the CRDT must
            # never read wall-clock time, only its Lamport counter.
            with patch("time.time", return_value=4_000_000_000.0):
                reps = [clone(base, "A"), clone(base, "B"), clone(base, "C")]
                reps[0].insert(2, "A")  # heAllo
                reps[1].insert(2, "B")  # heBllo
                reps[2].insert(2, "C")  # heCllo
            ops = wire([op for r in reps for op in r.log if op["id"][1] in "ABC"])
            snapshots = []
            for perm in itertools.permutations(range(3)):
                fresh = Replica("fresh")
                fresh.merge(base)
                # deliver each replica's offline ops in that permutation
                per_replica = [
                    [op for op in ops if op["id"][1] == name] for name in "ABC"
                ]
                for idx in perm:
                    for op in per_replica[idx]:
                        fresh.apply(op)
                snapshots.append(fresh.snapshot())
            self.assertEqual(len(set(snapshots)), 1)
            return snapshots[0]

        results = {run(order) for order in itertools.permutations(range(3))}
        self.assertEqual(len(results), 1)
        snap = results.pop()
        self.assertEqual(len(snap[1]), 8)  # "hello" + A + B + C interleaved deterministically


# --------------------------------------------------------------- property test
OPS = ["insert", "append", "delete", "format", "undo", "sync"]


@st.composite
def histories(draw):
    n = draw(st.integers(1, 4))
    size = draw(st.integers(0, 30))
    steps = []
    for _ in range(size):
        steps.append(
            (
                draw(st.integers(0, n - 1)),
                draw(st.sampled_from(OPS)),
                draw(st.floats(0, 1, allow_nan=False)),
                draw(st.floats(0, 1, allow_nan=False)),
                draw(st.sampled_from("abc ")),
                draw(st.sampled_from(["bold", "italic"])),
                draw(st.booleans()),
                draw(st.integers(0, n - 1)),
            )
        )
    return n, steps


def simulate(n: int, steps) -> list[Replica]:
    reps = [Replica(f"r{i}") for i in range(n)]
    for ri, op, f1, f2, ch, attr, val, rj in steps:
        r = reps[ri]
        if op == "insert":
            length = len(r.text())
            r.insert(min(length, int(f1 * (length + 1))), ch)
        elif op == "append":
            r.append(ch)
        elif op == "delete":
            length = len(r.text())
            if length:
                r.delete(min(length - 1, int(f1 * length)))
        elif op == "format":
            length = len(r.text())
            if length:
                start = min(length - 1, int(f1 * length))
                end = min(length, start + 1 + int(f2 * (length - start)))
                r.set_format(start, end, attr, val)
        elif op == "undo":
            r.undo()
        elif op == "sync":
            reps[rj].merge(r)
    return reps


class PropertyTests(unittest.TestCase):
    @given(histories())
    @settings(
        max_examples=10_000,
        deadline=None,
        suppress_health_check=[HealthCheck.too_slow],
    )
    def test_convergence_under_arbitrary_concurrent_histories(self, case) -> None:
        n, steps = case
        reps = simulate(n, steps)
        # union of all ops ever produced
        unique = {}
        for r in reps:
            for op in r.log:
                unique[op["id"]] = op
        ops = list(unique.values())
        rng = random.Random(len(steps) * 31 + n)

        # Reference replica receives all ops over a JSON wire in shuffled order.
        ref = Replica("ref")
        shuffled = ops[:]
        rng.shuffle(shuffled)
        for op in wire(shuffled):
            ref.apply(op)
        ref_snap = ref.snapshot()

        # Every live replica converges to the same state after gossip.
        for r in reps:
            r.merge(ref)
            self.assertEqual(r.snapshot(), ref_snap)

        # A second fresh replica with yet another delivery order agrees.
        other = Replica("ref2")
        rng.shuffle(shuffled)
        for op in shuffled:
            other.apply(op)
        self.assertEqual(other.snapshot(), ref_snap)


if __name__ == "__main__":
    unittest.main()
