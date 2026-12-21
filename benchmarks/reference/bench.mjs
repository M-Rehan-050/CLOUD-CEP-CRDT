// Reference benchmark: Yjs (NOT used in the implementation; comparison only).
// Run: node benchmarks/reference/bench.mjs
import * as Y from "yjs";

const N = 100_000;

// Offline replica: type N characters into a Y.Text.
const alice = new Y.Doc();
const textA = alice.getText("doc");
const t0 = performance.now();
alice.transact(() => {
  let s = "";
  for (let i = 0; i < N; i++) s += String.fromCharCode(97 + (i % 26));
  textA.insert(0, s);
});
const genMs = performance.now() - t0;

// Wire update, applied to a fresh replica.
const update = Y.encodeStateAsUpdate(alice);
const bob = new Y.Doc();
const t1 = performance.now();
Y.applyUpdate(bob, update);
const mergeMs = performance.now() - t1;

const textB = bob.getText("doc").toString();
if (textB !== textA.toString() || textB.length !== N) {
  throw new Error("Yjs merge did not reproduce the document");
}

const docBytes = Buffer.byteLength(textA.toString(), "utf8");
const out = {
  library: "yjs",
  version: "13.6.33",
  ops: N,
  generate_ms: +genMs.toFixed(3),
  merge_ms: +mergeMs.toFixed(3),
  doc_bytes: docBytes,
  update_bytes: update.byteLength,
  metadata_ratio: +(update.byteLength / docBytes).toFixed(3),
};
console.log(JSON.stringify(out));
