import test from "node:test";
import assert from "node:assert/strict";

import {
  planExchange,
  confirmedAfterExchange,
} from "../src/sync.ts";

import type { SyncResponse } from "../src/sync.ts";
import type { Operation } from "../src/crdt.ts";

function insert(clock: number): Operation {
  return {
    op: "insert",
    id: [clock, "client-a"],
    origin: null,
    char: "X",
  };
}

function response(): SyncResponse {
  return {
    ok: true,
    node: "node1",
    region: "region-a",
    received: 0,
    applied: 0,
    operations: [],
    missing_ids: [],
    text: "",
    runs: [],
  };
}

test("Confirmed operation is not uploaded repeatedly", () => {
  const operations = [insert(1), insert(2)];

  const confirmed = new Set([
    JSON.stringify(operations[0].id),
  ]);

  const plan = planExchange(
    operations,
    confirmed
  );

  assert.deepEqual(
    plan.outgoing,
    [operations[1]]
  );

  assert.equal(plan.knownIds.length, 2);
});

test("Fully synchronized document sends no operations", () => {
  const operations = [insert(1), insert(2)];

  const confirmed = new Set(
    operations.map(
      op => JSON.stringify(op.id)
    )
  );

  const plan = planExchange(
    operations,
    confirmed
  );

  assert.equal(plan.outgoing.length, 0);
});

test("Replica failover schedules missing operations", () => {
  const operations = [insert(1), insert(2)];

  const result = response();

  result.node = "node2";
  result.missing_ids = [["2"] as never];

  // Use the actual missing operation identity.
  result.missing_ids = [[2, "client-a"]];

  const confirmed = confirmedAfterExchange(
    operations,
    result
  );

  const plan = planExchange(
    operations,
    confirmed
  );

  assert.deepEqual(
    plan.outgoing,
    [operations[1]]
  );
});

test("Edits created during synchronization remain pending", () => {
  const snapshot = [insert(1)];

  const confirmed = confirmedAfterExchange(
    snapshot,
    response()
  );

  const current = [
    insert(1),
    insert(2),
  ];

  const plan = planExchange(
    current,
    confirmed
  );

  assert.deepEqual(
    plan.outgoing,
    [insert(2)]
  );
});

test("Received remote operations are confirmed", () => {
  const result = response();

  result.operations = [insert(2)];

  const confirmed = confirmedAfterExchange(
    [insert(1)],
    result
  );

  assert.equal(confirmed.size, 2);
});