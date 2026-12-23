import test from "node:test"
import assert from "node:assert/strict"
import { BrowserCRDT } from "../src/crdt.ts"

test("Local insertion", () => {
  const a = new BrowserCRDT("A")
  a.insert(0, "Hello")
  assert.equal(a.text(), "Hello")
})

test("Concurrent offline editing", () => {
  const a = new BrowserCRDT("A")
  const b = new BrowserCRDT("B")

  a.insert(0, "Hello ")
  b.merge(a.getOps())

  a.insert(6, "World")
  b.insert(6, "Pakistan")

  const opsA = a.getOps()
  const opsB = b.getOps()

  a.merge(opsB)
  b.merge(opsA)

  assert.equal(a.text(), b.text())
  assert.ok(a.text().includes("World"))
  assert.ok(a.text().includes("Pakistan"))
})

test("Out-of-order and duplicate operations", () => {
  const a = new BrowserCRDT("A")
  const b = new BrowserCRDT("B")

  a.insert(0, "SyncWrite")

  const ops = a.getOps()

  b.merge([...ops].reverse())
  b.merge(ops)

  assert.equal(a.text(), b.text())
  assert.equal(b.getOps().length, ops.length)
})

test("Deletion synchronization", () => {
  const a = new BrowserCRDT("A")
  const b = new BrowserCRDT("B")

  a.insert(0, "HELLO")
  b.merge(a.getOps())

  a.delete(1, 2)
  b.merge(a.getOps())

  assert.equal(a.text(), "HLLO")
  assert.equal(b.text(), "HLLO")
})

test("Formatting synchronization", () => {
  const a = new BrowserCRDT("A")
  const b = new BrowserCRDT("B")

  a.insert(0, "Cloud CEP")
  a.format(0, 5, "bold", true)

  b.merge(a.getOps())

  assert.deepEqual(a.runs(), b.runs())
  assert.equal(b.runs()[0].bold, true)
})

test("Three replicas converge after offline edits", () => {
  const replicas = ["A", "B", "C"].map(
    id => new BrowserCRDT(id)
  )

  replicas[0].insert(0, "Hello ")

  for (const replica of replicas) {
    replica.merge(replicas[0].getOps())
  }

  replicas[0].insert(6, "World")
  replicas[1].insert(6, "Pakistan")
  replicas[2].insert(6, "Everyone")

  const allOps = replicas.flatMap(r => r.getOps())

  replicas[0].merge(allOps)
  replicas[1].merge([...allOps].reverse())
  replicas[2].merge(allOps)

  assert.equal(replicas[0].text(), replicas[1].text())
  assert.equal(replicas[1].text(), replicas[2].text())
})