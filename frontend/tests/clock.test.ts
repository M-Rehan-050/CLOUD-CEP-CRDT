import { UndoHistory } from "../src/undo.ts";
import test from "node:test";
import assert from "node:assert/strict";

import {
  BrowserCRDT,
  MAX_CLOCK,
} from "../src/crdt.ts";

import type {
  Operation,
} from "../src/crdt.ts";

function operation(clock: number): Operation {
  return {
    op: "insert",
    id: [clock, "remote"],
    origin: null,
    char: "X",
  };
}

test("Reject unsafe operation clocks", () => {
  const crdt = new BrowserCRDT("local");

  assert.throws(
    () => crdt.merge([
      operation(Number.MAX_SAFE_INTEGER)
    ]),
    /Invalid CRDT operation clock/
  );
});

test("Reject zero and fractional clocks", () => {
  const crdt = new BrowserCRDT("local");

  for (const clock of [0, -1, 1.5, NaN]) {
    assert.throws(
      () => crdt.merge([operation(clock)]),
      /Invalid CRDT operation clock/
    );
  }
});

test("Invalid batch is rejected before mutation", () => {
  const crdt = new BrowserCRDT("local");

  assert.throws(
    () => crdt.merge([
      operation(1),
      operation(MAX_CLOCK + 1),
    ]),
    /Invalid CRDT operation clock/
  );

  assert.equal(crdt.getOps().length, 0);
});

test("Prevent local clock exhaustion", () => {
  const crdt = new BrowserCRDT("local");

  crdt.merge([operation(MAX_CLOCK)]);

  assert.throws(
    () => crdt.insert(0, "A"),
    /CRDT clock limit reached/
  );
});

test("Undo history survives clock exhaustion", () => {
  const crdt = new BrowserCRDT("local");
  const history = new UndoHistory();

  history.capture(crdt, () => {
    crdt.insert(0, "A");
  });

  const depthBefore = history.depth;

  crdt.merge([operation(MAX_CLOCK)]);

  assert.throws(
    () => history.undo(crdt),
    /clock/i
  );

  assert.equal(history.depth, depthBefore);
});
