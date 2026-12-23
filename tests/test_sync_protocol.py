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
