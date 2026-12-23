import { MAX_CLOCK } from "./crdt.ts";
import type {
  BrowserCRDT,
  Operation,
  Id,
  Mark,
} from "./crdt";

// =========================================
// OPERATION TYPES
// =========================================

type RegisterOperation = Extract<
  Operation,
  { op: "set_deleted" | "format" }
>;

type UndoItem =
  | {
      kind: "insert";
      target: Id;
    }
  | {
      kind: "delete";
      target: Id;
      previous: boolean;
      expected: boolean;
    }
  | {
      kind: "format";
      target: Id;
      attr: Mark;
      previous: boolean;
      expected: boolean;
    };

// =========================================
// LAMPORT ID COMPARISON
// =========================================

function compare(a: Id, b: Id): number {
  return (
    a[0] - b[0] ||
    (a[1] < b[1] ? -1 : a[1] > b[1] ? 1 : 0)
  );
}

// =========================================
// REGISTER IDENTIFICATION
// =========================================

function registerKey(op: RegisterOperation): string {
  return JSON.stringify([
    op.target,
    op.op,
    op.op === "format" ? op.attr : "",
  ]);
}

// =========================================
// LAST-WRITE-WINS REGISTERS
// =========================================

function winningRegisters(operations: Operation[]) {
  const registers = new Map<
    string,
    RegisterOperation
  >();

  for (const op of operations) {
    if (op.op === "insert") continue;

    const key = registerKey(op);

    const current = registers.get(key);

    if (!current || compare(op.id, current.id) > 0) {
      registers.set(key, op);
    }
  }

  return registers;
}

// =========================================
// PER-USER UNDO ENGINE
// =========================================

export class UndoHistory {
  private groups: UndoItem[][] = [];

  // =======================================
  // EXPORT UNDO HISTORY FOR INDEXEDDB
  // =======================================

  snapshot(): UndoItem[][] {
    return structuredClone(this.groups);
  }

  // =======================================
  // RESTORE UNDO HISTORY FROM INDEXEDDB
  // =======================================

  restore(groups: UndoItem[][]): void {
    this.groups = structuredClone(groups);
  }

  // =======================================
  // UNDO HISTORY COUNTER
  // =======================================

  get depth(): number {
    return this.groups.length;
  }

  // =======================================
  // CAPTURE LOCAL EDITING ACTIONS
  // =======================================

  capture(crdt: BrowserCRDT, action: () => void) {
    const before = crdt.getOps();

    const existing = new Set(
      before.map((op) => JSON.stringify(op.id))
    );

    const registers = winningRegisters(before);

    action();

    const group: UndoItem[] = [];

    for (const op of crdt.getOps()) {
      if (existing.has(JSON.stringify(op.id))) {
        continue;
      }

      // Only record operations from this user.

      if (op.id[1] !== crdt.replicaId) {
        continue;
      }

      // Record character insertion.

      if (op.op === "insert") {
        group.push({
          kind: "insert",
          target: op.id,
        });

        continue;
      }

      const key = registerKey(op);

      const previous =
        registers.get(key)?.value ?? false;

      if (previous !== op.value) {

        // Record character deletion.

        if (op.op === "set_deleted") {
          group.push({
            kind: "delete",
            target: op.target,
            previous,
            expected: op.value,
          });
        } else {

          // Record rich-text formatting.

          group.push({
            kind: "format",
            target: op.target,
            attr: op.attr,
            previous,
            expected: op.value,
          });
        }
      }

      registers.set(key, op);
    }

    if (group.length > 0) {
      this.groups.push(group);
    }
  }

  // =======================================
  // GENERATE COMPENSATING UNDO OPERATIONS
  // =======================================

  undo(crdt: BrowserCRDT): Operation[] {
    const group = this.groups.pop();

    if (!group) return [];

    const operations = crdt.getOps();

    const registers = winningRegisters(operations);

    let clock = operations.reduce(
      (maximum, op) => Math.max(maximum, op.id[0]),
      0
    );

    if (
      !Number.isSafeInteger(clock) ||
      group.length > MAX_CLOCK - clock
    ) {
      // Preserve undo history if there is insufficient clock capacity.
      this.groups.push(group);

      throw new Error("Insufficient CRDT clock capacity for undo");
    }

    function nextId(): Id {
      if (clock >= MAX_CLOCK) {
        throw new Error("CRDT clock limit reached");
      }

      clock++;

      return [clock, crdt.replicaId];
    }

    const emitted: Operation[] = [];

    // Undo grouped operations in reverse order.

    for (const item of [...group].reverse()) {
      let inverse: RegisterOperation;

      // ===================================
      // UNDO CHARACTER INSERTION
      // ===================================

      if (item.kind === "insert") {
        const key = JSON.stringify([
          item.target,
          "set_deleted",
          "",
        ]);

        // Skip characters already deleted.

        if (registers.get(key)?.value === true) {
          continue;
        }

        inverse = {
          op: "set_deleted",
          id: nextId(),
          target: item.target,
          value: true,
        };

      } else {

        const key = JSON.stringify([
          item.target,

          item.kind === "delete"
            ? "set_deleted"
            : "format",

          item.kind === "format"
            ? item.attr
            : "",
        ]);

        const winner = registers.get(key);

        // Do not overwrite a currently winning
        // operation produced by a different user.

        if (
          !winner ||
          winner.id[1] !== crdt.replicaId ||
          winner.value !== item.expected
        ) {
          continue;
        }

        // =================================
        // UNDO CHARACTER DELETION
        // =================================

        if (item.kind === "delete") {
          inverse = {
            op: "set_deleted",
            id: nextId(),
            target: item.target,
            value: item.previous,
          };

        } else {

          // ===============================
          // UNDO RICH-TEXT FORMATTING
          // ===============================

          inverse = {
            op: "format",
            id: nextId(),
            target: item.target,
            attr: item.attr,
            value: item.previous,
          };
        }
      }

      emitted.push(inverse);

      registers.set(
        registerKey(inverse),
        inverse
      );
    }

    // Apply the generated undo operations
    // to the local sequence CRDT.

    crdt.merge(emitted);

    return emitted;
  }
}