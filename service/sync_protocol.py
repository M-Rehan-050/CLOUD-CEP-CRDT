"""Operation exchange protocol for browser CRDT clients."""

import json
import re

MAX_OPERATIONS = 200_000
MAX_CLOCK = 9_007_199_254_740_991

REPLICA_PATTERN = re.compile(
    r"^[A-Za-z0-9_-]{1,128}$"
)


def validate_id(value):
    """Validate a Lamport timestamp and replica identity."""

    if not isinstance(value, (list, tuple)):
        raise ValueError("Operation ID must be an array")

    if len(value) != 2:
        raise ValueError("Invalid operation ID length")

    clock, replica = value

    if (
        type(clock) is not int
        or clock < 1
        or clock > MAX_CLOCK
    ):
        raise ValueError("Invalid Lamport clock")

    if (
        not isinstance(replica, str)
        or not REPLICA_PATTERN.fullmatch(replica)
    ):
        raise ValueError("Invalid replica identity")

    return [clock, replica]


def validate_operations(operations):
    """Validate all operations before applying any of them."""

    if not isinstance(operations, list):
        raise ValueError("operations must be an array")

    if len(operations) > MAX_OPERATIONS:
        raise ValueError("Operation batch is too large")

    result = []
    unique = {}

    for item in operations:
        if not isinstance(item, dict):
            raise ValueError("Invalid operation")

        kind = item.get("op")
        operation_id = validate_id(item.get("id"))

        if kind == "insert":
            origin = item.get("origin")

            if origin is not None:
                origin = validate_id(origin)

                if origin[0] >= operation_id[0]:
                    raise ValueError(
                        "Invalid insertion dependency"
                    )

            char = item.get("char")

            if (
                not isinstance(char, str)
                or len(char) != 1
                or 0xD800 <= ord(char) <= 0xDFFF
            ):
                raise ValueError(
                    "Insert requires one Unicode character"
                )

            operation = {
                "op": "insert",
                "id": operation_id,
                "origin": origin,
                "char": char,
            }

        elif kind in ("set_deleted", "format"):
            target = validate_id(item.get("target"))

            if target[0] >= operation_id[0]:
                raise ValueError(
                    "Invalid operation dependency"
                )

            value = item.get("value")

            if type(value) is not bool:
                raise ValueError(
                    "Operation value must be boolean"
                )

            operation = {
                "op": kind,
                "id": operation_id,
                "target": target,
                "value": value,
            }

            if kind == "format":
                attr = item.get("attr")

                if attr not in ("bold", "italic"):
                    raise ValueError(
                        "Unsupported formatting attribute"
                    )

                operation["attr"] = attr

        else:
            raise ValueError(
                f"Unsupported operation: {kind}"
            )

        key = tuple(operation_id)

        if key in unique:
            if unique[key] != operation:
                raise ValueError(
                    "Conflicting operations share one ID"
                )

            continue

        unique[key] = operation
        result.append(operation)

    # Process causal dependencies before dependent operations.

    result.sort(key=lambda op: tuple(op["id"]))

    return result


def decode_sync_request(body):
    """Decode and validate a synchronization request."""

    request = json.loads(body or b"{}")

    if not isinstance(request, dict):
        raise ValueError("Invalid synchronization request")

    return validate_operations(
        request.get("operations")
    )


def check_conflicts(existing, incoming):
    """Reject different operations with the same permanent ID."""

    known = {
        tuple(op["id"]): json.dumps(
            op,
            sort_keys=True
        )
        for op in existing
    }

    for op in incoming:
        key = tuple(op["id"])

        encoded = json.dumps(
            op,
            sort_keys=True
        )

        if key in known and known[key] != encoded:
            raise ValueError(
                f"Conflicting operation ID: {key}"
            )