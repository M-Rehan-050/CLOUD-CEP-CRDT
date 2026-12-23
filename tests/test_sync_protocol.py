import pytest

from service.sync_protocol import (
    validate_operations,
    check_conflicts,
)


def insert(clock=1, char="X"):
    return {
        "op": "insert",
        "id": [clock, "test-client"],
        "origin": None,
        "char": char,
    }


def test_valid_sync_insert():
    op = insert()

    assert validate_operations([op]) == [op]


def test_duplicate_sync_operation():
    op = insert()

    assert len(
        validate_operations([op, op])
    ) == 1


def test_conflicting_sync_operation_ids():
    with pytest.raises(ValueError):
        validate_operations([
            insert(char="X"),
            insert(char="Y"),
        ])


def test_invalid_sync_character():
    with pytest.raises(ValueError):
        validate_operations([
            insert(char="Multiple characters")
        ])


def test_conflict_with_existing_operation():
    existing = [insert(char="X")]
    incoming = [insert(char="Y")]

    with pytest.raises(ValueError):
        check_conflicts(existing, incoming)


def test_causal_operation_order():
    first = insert(clock=1)

    second = {
        "op": "format",
        "id": [2, "test-client"],
        "target": [1, "test-client"],
        "attr": "bold",
        "value": True,
    }

    ordered = validate_operations([
        second,
        first,
    ])

    assert ordered == [first, second]

def test_excessive_clock_rejected():
    with pytest.raises(ValueError):
        validate_operations([
            insert(clock=9_007_199_254_740_991)
        ])


def test_excessive_clock_advance_rejected():
    existing = [insert(clock=1)]

    incoming = [
        insert(clock=500_000)
    ]

    with pytest.raises(
        ValueError,
        match="Lamport clock advance exceeds limit"
    ):
        check_conflicts(existing, incoming)


def test_large_legitimate_offline_clock_accepted():
    existing = [insert(clock=1)]

    incoming = [
        insert(clock=100_001)
    ]

    check_conflicts(existing, incoming)


def test_normal_clock_advance_accepted():
    existing = [insert(clock=100)]

    incoming = [
        insert(clock=101)
    ]

    check_conflicts(existing, incoming)


def test_known_operation_can_be_retransmitted():
    operation = insert(clock=500_000)

    check_conflicts(
        [operation],
        [operation]
    )


def test_incremental_sync_returns_unseen_operations():
    from service.sync_protocol import select_sync_delta

    server = [
        insert(clock=1),
        insert(clock=2),
        insert(clock=3),
    ]

    known = {
        (1, "test-client"),
        (2, "test-client"),
    }

    operations, missing = select_sync_delta(
        server, known
    )

    assert operations == [insert(clock=3)]
    assert missing == []


def test_incremental_sync_detects_missing_server_operations():
    from service.sync_protocol import select_sync_delta

    server = [insert(clock=1)]

    known = {
        (1, "test-client"),
        (2, "test-client"),
    }

    operations, missing = select_sync_delta(
        server, known
    )

    assert operations == []
    assert missing == [[2, "test-client"]]


def test_incremental_sync_no_repeated_payload():
    from service.sync_protocol import select_sync_delta

    server = [
        insert(clock=1),
        insert(clock=2),
    ]

    known = {
        (1, "test-client"),
        (2, "test-client"),
    }

    operations, missing = select_sync_delta(
        server, known
    )

    assert operations == []
    assert missing == []


def test_legacy_sync_returns_full_history():
    from service.sync_protocol import select_sync_delta

    server = [
        insert(clock=1),
        insert(clock=2),
    ]

    operations, missing = select_sync_delta(
        server, None
    )

    assert operations == server
    assert missing == []


def test_invalid_inventory_rejected():
    import json

    from service.sync_protocol import decode_sync_exchange

    body = json.dumps({
        "operations": [],
        "known_ids": "invalid"
    }).encode()

    with pytest.raises(ValueError):
        decode_sync_exchange(body)