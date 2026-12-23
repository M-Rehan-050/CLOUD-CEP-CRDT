export type Id = [number, string]
export type Mark = "bold" | "italic"

export type Operation =
  | {
      op: "insert"
      id: Id
      origin: Id | null
      char: string
    }
  | {
      op: "set_deleted"
      id: Id
      target: Id
      value: boolean
    }
  | {
      op: "format"
      id: Id
      target: Id
      attr: Mark
      value: boolean
    }

interface Character {
  id: Id
  origin: Id | null
  char: string
  deleted: boolean
  deletedTs?: Id
  formats: Map<Mark, { value: boolean; id: Id }>
}

export interface RichRun {
  text: string
  bold: boolean
  italic: boolean
}

const key = (id: Id | null): string =>
  id === null ? "HEAD" : JSON.stringify(id)

function compare(a: Id, b: Id): number {
  return a[0] - b[0] ||
    (a[1] < b[1] ? -1 : a[1] > b[1] ? 1 : 0)
}

export const MAX_CLOCK = 1_000_000_000_000;

export class BrowserCRDT {
  private clock = 0
  private operations = new Map<string, Operation>()

  readonly replicaId: string;

  constructor(replicaId: string) {
    this.replicaId = replicaId;
  }

  private nextId(): Id {
    if (
      !Number.isSafeInteger(this.clock) ||
      this.clock >= MAX_CLOCK
    ) {
      throw new Error("CRDT clock limit reached")
    }

    this.clock += 1
    return [this.clock, this.replicaId]
  }

  merge(ops: Operation[]): void {
    // Validate all timestamps before mutating the replica.

    for (const op of ops) {
      const clock = op.id[0]

      if (
        !Number.isSafeInteger(clock) ||
        clock < 1 ||
        clock > MAX_CLOCK
      ) {
        throw new Error("Invalid CRDT operation clock")
      }
    }

    for (const op of ops) {
      const id = key(op.id)

      this.clock = Math.max(this.clock, op.id[0])

      if (!this.operations.has(id)) {
        this.operations.set(id, op)
      }
    }
  }

  getOps(): Operation[] {
    return [...this.operations.values()]
  }

  private materialize(): Character[] {
    const nodes = new Map<string, Character>()

    // Build all inserted characters first.
    for (const op of this.operations.values()) {
      if (op.op === "insert") {
        nodes.set(key(op.id), {
          id: op.id,
          origin: op.origin,
          char: op.char,
          deleted: false,
          formats: new Map()
        })
      }
    }

    // Apply the winning deletion and formatting registers.
    for (const op of this.operations.values()) {
      if (op.op === "insert") continue

      const node = nodes.get(key(op.target))

      // Missing dependencies may arrive in a later synchronization.
      if (!node) continue

      if (op.op === "set_deleted") {
        if (!node.deletedTs ||
            compare(op.id, node.deletedTs) > 0) {
          node.deleted = op.value
          node.deletedTs = op.id
        }
      }

      if (op.op === "format") {
        const current = node.formats.get(op.attr)

        if (!current || compare(op.id, current.id) > 0) {
          node.formats.set(op.attr, {
            value: op.value,
            id: op.id
          })
        }
      }
    }

    const children = new Map<string, Character[]>()

    for (const node of nodes.values()) {
      const parent = key(node.origin)
      const group = children.get(parent) ?? []

      group.push(node)
      children.set(parent, group)
    }

    for (const group of children.values()) {
      group.sort((a, b) => compare(b.id, a.id))
    }

    // Iterative preorder traversal matches Python's RGA ordering.
    const stack = [...(children.get("HEAD") ?? [])].reverse()
    const ordered: Character[] = []

    while (stack.length) {
      const node = stack.pop()!
      ordered.push(node)

      const next = children.get(key(node.id)) ?? []

      for (let i = next.length - 1; i >= 0; i--) {
        stack.push(next[i])
      }
    }

    return ordered
  }

  visible(): Character[] {
    return this.materialize().filter(node => !node.deleted)
  }

  text(): string {
    return this.visible().map(node => node.char).join("")
  }

  insert(index: number, text: string): Operation[] {
    const visible = this.visible()

    if (index < 0 || index > visible.length) {
      throw new RangeError("Invalid insertion position")
    }

    let origin = index === 0
      ? null
      : visible[index - 1].id

    const ops: Operation[] = []

    for (const char of Array.from(text)) {
      const id = this.nextId()

      const op: Operation = {
        op: "insert",
        id,
        origin,
        char
      }

      ops.push(op)
      origin = id
    }

    this.merge(ops)
    return ops
  }

  delete(start: number, end: number): Operation[] {
    const visible = this.visible()

    if (start < 0 || end > visible.length || start > end) {
      throw new RangeError("Invalid deletion range")
    }

    const ops: Operation[] = visible
      .slice(start, end)
      .map(node => ({
        op: "set_deleted",
        id: this.nextId(),
        target: node.id,
        value: true
      }))

    this.merge(ops)
    return ops
  }

  format(
    start: number,
    end: number,
    attr: Mark,
    value: boolean
  ): Operation[] {
    const visible = this.visible()

    if (start < 0 || end > visible.length || start > end) {
      throw new RangeError("Invalid formatting range")
    }

    const ops: Operation[] = visible
      .slice(start, end)
      .map(node => ({
        op: "format",
        id: this.nextId(),
        target: node.id,
        attr,
        value
      }))

    this.merge(ops)
    return ops
  }

  runs(): RichRun[] {
    const result: RichRun[] = []

    for (const node of this.visible()) {
      const bold = node.formats.get("bold")?.value ?? false

      const italic =
        node.formats.get("italic")?.value ?? false

      const last = result[result.length - 1]

      if (last &&
          last.bold === bold &&
          last.italic === italic) {
        last.text += node.char
      } else {
        result.push({
          text: node.char,
          bold,
          italic
        })
      }
    }

    return result
  }
}
