import test from "node:test";
import assert from "node:assert/strict";

import { BrowserCRDT } from "../src/crdt.ts";
import { UndoHistory } from "../src/undo.ts";

test("Undo local insertion", () => {
  const crdt = new BrowserCRDT("Rehan");

  const history = new UndoHistory();

  history.capture(crdt, () => {
    crdt.insert(0, "Hello");
  });

  assert.equal(crdt.text(), "Hello");

  history.undo(crdt);

  assert.equal(crdt.text(), "");
  assert.equal(history.depth, 0);
});

test("Undo local deletion", () => {
  const crdt = new BrowserCRDT("Rehan");

  const history = new UndoHistory();

  crdt.insert(0, "Hello");

  history.capture(crdt, () => {
    crdt.delete(1, 4);
  });

  assert.equal(crdt.text(), "Ho");

  history.undo(crdt);

  assert.equal(crdt.text(), "Hello");
});

test("Undo rich-text formatting", () => {
  const crdt = new BrowserCRDT("Rehan");

  const history = new UndoHistory();

  crdt.insert(0, "Hello");

  history.capture(crdt, () => {
    crdt.format(0, 5, "bold", true);
  });

  assert.equal(crdt.runs()[0].bold, true);

  history.undo(crdt);

  assert.equal(crdt.runs()[0].bold, false);
});

test("Undo preserves another user's insertion", () => {
  const rehan = new BrowserCRDT("Rehan");
  const ali = new BrowserCRDT("Ali");

  const history = new UndoHistory();

  history.capture(rehan, () => {
    rehan.insert(0, "Hello");
  });

  ali.merge(rehan.getOps());

  ali.insert(5, "World");

  rehan.merge(ali.getOps());

  assert.equal(rehan.text(), "HelloWorld");

  history.undo(rehan);

  assert.equal(rehan.text(), "World");

  ali.merge(rehan.getOps());

  assert.equal(ali.text(), "World");
});

test("Undo preserves a remote winning format", () => {
  const rehan = new BrowserCRDT("Rehan");
  const ali = new BrowserCRDT("Ali");

  const history = new UndoHistory();

  rehan.insert(0, "A");

  history.capture(rehan, () => {
    rehan.format(0, 1, "bold", true);
  });

  ali.merge(rehan.getOps());

  ali.format(0, 1, "bold", true);

  rehan.merge(ali.getOps());

  history.undo(rehan);

  assert.equal(rehan.runs()[0].bold, true);
});

test("Undo grouped text replacement", () => {
  const crdt = new BrowserCRDT("Rehan");

  const history = new UndoHistory();

  crdt.insert(0, "Hello");

  history.capture(crdt, () => {
    crdt.delete(0, 5);
    crdt.insert(0, "World");
  });

  assert.equal(crdt.text(), "World");

  history.undo(crdt);

  assert.equal(crdt.text(), "Hello");
});
test("Undo history survives replica restoration", () => {
  const original = new BrowserCRDT("Rehan");

  const history = new UndoHistory();

  history.capture(original, () => {
    original.insert(0, "Hello SyncWrite");
  });

  const saved = JSON.parse(
    JSON.stringify({
      replicaId: original.replicaId,
      operations: original.getOps(),
      undoHistory: history.snapshot(),
    })
  );

  const restored = new BrowserCRDT(
    saved.replicaId
  );

  restored.merge(saved.operations);

  const restoredHistory = new UndoHistory();

  restoredHistory.restore(saved.undoHistory);

  assert.equal(
    restored.text(),
    "Hello SyncWrite"
  );

  assert.equal(restoredHistory.depth, 1);

  restoredHistory.undo(restored);

  assert.equal(restored.text(), "");
});
