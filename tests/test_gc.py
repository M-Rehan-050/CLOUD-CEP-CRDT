"""Tests for tombstone GC, version-vector stability and compact state codec."""
from __future__ import annotations

import unittest

from hypothesis import HealthCheck, given, settings, strategies as st

from crdt.sequence import Replica


def clone(replica: Replica, new_id: str) -> Replica:
    other = Replica(new_id)
    other.merge(replica)
    return other


class GcTests(unittest.TestCase):
    def test_leaf_tombstones_collected_and_undo_purged(self) -> None:
        r = Replica("a")
        for ch in "abcd":
            r.append(ch)
        r.delete(2, 4)  # remove suffix "cd" (leaves, so collectable)
        self.assertEqual(r.text(), "ab")
        self.assertEqual(r.gc(), 2)
        self.assertEqual(r.text(), "ab")
        # undo entries touching collected chars are gone; undo now removes "b"
        r.undo()
        self.assertEqual(r.text(), "a")

    def test_gc_waits_for_all_members_to_ack(self) -> None:
        a = Replica("a")
        for ch in "hello world":
            a.append(ch)
        b = clone(a, "b")
        a.add_member("b")
        b.add_member("a")
        a.merge(b)  # exchange version vectors

        a.delete(5, 11)  # remove " world"
        self.assertEqual(a.gc(), 0)  # b has not seen the delete yet
        self.assertEqual(a.text(), "hello")

        b.merge(a)  # b receives delete
        self.assertEqual(b.text(), "hello")
        # b has heard from every member (a produced the delete, b applied it)
        self.assertEqual(b.gc(), 6)
        self.assertEqual(a.gc(), 0)  # a still lacks b's acknowledgement
        a.merge(b)  # a learns b has seen it
        self.assertEqual(a.gc(), 6)
        self.assertEqual(a.snapshot(), b.snapshot())
        self.assertEqual(a.text(), "hello")

    def test_offline_member_blocks_gc_until_it_syncs(self) -> None:
        base = Replica("a")
        for ch in "shared document":
            base.append(ch)
        b = clone(base, "b")
        c = clone(base, "c")  # offline for days
        for r in (base, b, c):
            r.add_member("a")
            r.add_member("b")
            r.add_member("c")
        base.merge(b)
        b.merge(base)

        base.delete(7, 15)  # "document" removed while c is offline
        b.merge(base)
        base.merge(b)
        self.assertEqual(base.gc(), 0)  # c blocks collection
        self.assertEqual(b.gc(), 0)
        self.assertEqual(base.text(), "shared ")

        # c comes back and syncs; now everyone can collect.
        c.merge(base)
        base.merge(c)
        b.merge(c)
        c.merge(b)
        self.assertGreater(base.gc(), 0)
        b.gc()
        c.gc()
        self.assertEqual(base.snapshot(), b.snapshot())
        self.assertEqual(b.snapshot(), c.snapshot())
        self.assertEqual(base.text(), "shared ")

    def test_non_leaf_tombstones_are_kept_as_anchors(self) -> None:
        r = Replica("a")
        for ch in "abcdef":
            r.append(ch)
        r.delete(1, 3)  # "bc" in the middle, "def" hangs below
        r.gc()
        self.assertEqual(r.text(), "adef")

    def test_gc_with_formatting_and_concurrent_edits(self) -> None:
        a = Replica("a")
        for ch in "hello":
            a.append(ch)
        b = clone(a, "b")
        a.add_member("b")
        b.add_member("a")
        a.merge(b)
        a.set_format(0, 5, "bold", True)
        a.delete(4, 5)  # delete formatted "o"
        b.insert(0, ">")
        a.merge(b)
        b.merge(a)
        a.merge(b)  # a receives b's acknowledgement of a's delete
        a.gc()
        b.gc()
        self.assertEqual(a.snapshot(), b.snapshot())
        self.assertEqual(a.text(), ">hell")
        self.assertEqual(a.runs(), [(">", ()), ("hell", ("bold",))])

    def test_gc_waits_for_in_flight_insert_referencing_tombstone(self) -> None:
        """Stability must also mean we received every op members are known to have seen.

        r2 inserts "c" after "b", r1 deletes "b", r2 sees the delete. r3 gets
        the delete and the vectors (claiming r2 saw everything) but not r2's
        insert yet. Collecting "b" here would orphan r2's insert forever.
        """
        r1, r2, r3 = Replica("r1"), Replica("r2"), Replica("r3")
        for r in (r1, r2, r3):
            for m in ("r1", "r2", "r3"):
                r.add_member(m)
        r1.append("a")
        r1.append("b")
        r2.merge(r1)
        r2.insert(2, "c")  # origin "b", typed while "b" was still live
        r1.merge(r2)
        r1.delete(1, 2)  # delete "b"
        r2.merge(r1)  # r2 has seen the delete
        r1.merge(r2)

        # r3 receives a, b and the delete, but r2's insert is still in flight.
        for op in r1.log:
            if (op["op"] == "insert" and op["id"][1] == "r1") or op["id"] == (4, "r1"):
                r3.apply(op)
        r3.merge_vectors(r1.vectors)
        r3.merge_vectors(r2.vectors)
        self.assertFalse(r3.stable((4, "r1")))
        self.assertEqual(r3.gc(), 0)

        # The in-flight insert arrives; now GC is safe and everyone converges.
        r3.merge(r2)
        self.assertTrue(r3.stable((4, "r1")))
        self.assertEqual(len(r3._pending), 0)  # insert applied, not orphaned
        r3.gc()
        r1.gc()
        r2.gc()
        self.assertEqual(r1.text(), "ac")
        self.assertEqual(r3.text(), "ac")
        self.assertEqual(r1.snapshot(), r2.snapshot())
        self.assertEqual(r1.snapshot(), r3.snapshot())

    def test_undo_delete_after_peer_gc_converges(self) -> None:
        """Undo of a delete must not resurrect a tombstone a peer already collected."""
        a, b = Replica("a"), Replica("b")
        for r in (a, b):
            r.add_member("a")
            r.add_member("b")
        a.append("a")
        a.append("b")
        b.merge(a)
        b.delete(1)
        a.merge(b)
        self.assertEqual(a.gc(), 1)  # a collects "b" while b's undo entry survives
        b.undo()
        a.merge(b)
        self.assertEqual(a.text(), "ab")
        self.assertEqual(a.text(), b.text())
        b.merge_vectors(a.vectors)  # learn that a saw the delete and the reinsert
        self.assertEqual(b.gc(), 1)
        self.assertEqual(a.snapshot(), b.snapshot())


class CodecTests(unittest.TestCase):
    def test_export_import_roundtrip(self) -> None:
        r = Replica("a")
        for ch in "hello":
            r.append(ch)
        r.set_format(0, 2, "bold", True)
        r.set_format(1, 3, "italic", True)
        r.delete(3, 4)
        r.gc()
        expected = r.snapshot()
        for compress in (True, False):
            data = r.export_state(compress=compress)
            restored = Replica.from_state("restored", data)
            self.assertEqual(restored.snapshot(), expected)
            self.assertEqual(restored.text(), "helo")
            self.assertEqual(
                restored.runs(),
                [("h", ("bold",)), ("e", ("bold", "italic")), ("l", ("italic",)), ("o", ())],
            )

    def test_restored_replica_keeps_converging(self) -> None:
        a = Replica("a")
        for ch in "abc":
            a.append(ch)
        data = a.export_state()
        b = Replica.from_state("b", data)
        a.add_member("b")
        b.add_member("a")
        a.merge(b)
        b.merge(a)
        a.insert(1, "X")
        b.delete(0)
        a.merge(b)
        b.merge(a)
        self.assertEqual(a.snapshot(), b.snapshot())
        self.assertEqual(a.text(), "Xbc")


@st.composite
def histories(draw):
    n = draw(st.integers(1, 3))
    steps = draw(
        st.lists(
            st.tuples(
                st.integers(0, n - 1),
                st.sampled_from(["insert", "append", "delete", "format", "undo", "sync"]),
                st.floats(0, 1, allow_nan=False),
                st.sampled_from("ab "),
                st.sampled_from(["bold", "italic"]),
                st.booleans(),
                st.integers(0, n - 1),
            ),
            max_size=25,
        )
    )
    return n, steps


class GcPropertyTests(unittest.TestCase):
    @given(histories())
    @settings(
        max_examples=300,
        deadline=None,
        suppress_health_check=[HealthCheck.too_slow],
    )
    def test_gc_and_state_roundtrip_converge(self, case) -> None:
        n, steps = case
        reps = [Replica(f"r{i}") for i in range(n)]
        for ri, op, f1, ch, attr, val, rj in steps:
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
                    end = min(length, start + 1 + int(f1 * (length - start)))
                    r.set_format(start, end, attr, val)
            elif op == "undo":
                r.undo()
            elif op == "sync":
                reps[rj].merge(r)
        # full gossip so every member has acknowledged every op
        for _ in range(2):
            for r in reps:
                for other in reps:
                    r.merge(other)
        for r in reps:
            r.gc()
        reference = reps[0].snapshot()
        for r in reps:
            self.assertEqual(r.snapshot(), reference)
        # state snapshots round-trip identically
        for compress in (True, False):
            for r in reps:
                restored = Replica.from_state("fresh", r.export_state(compress=compress))
                self.assertEqual(restored.snapshot(), reference)
                self.assertEqual(restored.text(), reps[0].text())


if __name__ == "__main__":
    unittest.main()
