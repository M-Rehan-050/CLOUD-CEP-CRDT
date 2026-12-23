import test from "node:test";
import assert from "node:assert/strict";

import { BrowserCRDT } from "../src/crdt.ts";

test("Orphan insertion becomes visible when its parent arrives", () => {
  const crdt = new BrowserCRDT("local");

  crdt.merge([
    {
      op: "insert",
      id: [2, "remote"],
      origin: [1, "remote"],
      char: "B",
    },
  ]);

  assert.equal(crdt.text(), "");
  assert.equal(crdt.getOps().length, 1);

  crdt.merge([
    {
      op: "insert",
      id: [1, "remote"],
      origin: null,
      char: "A",
    },
  ]);

  assert.equal(crdt.text(), "AB");
});

test("Formatting received before its target is retained", () => {
  const crdt = new BrowserCRDT("local");

  crdt.merge([
    {
      op: "format",
      id: [2, "remote"],
      target: [1, "remote"],
      attr: "bold",
      value: true,
    },
  ]);

  crdt.merge([
    {
      op: "insert",
      id: [1, "remote"],
      origin: null,
      char: "A",
    },
  ]);

  assert.deepEqual(
    crdt.runs(),
    [{
      text: "A",
      bold: true,
      italic: false,
    }]
  );
});