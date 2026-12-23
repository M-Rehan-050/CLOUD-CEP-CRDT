import type { Id, Operation } from "./crdt";

export interface SyncResponse {
  ok: boolean;
  node: string;
  region: string;
  received: number;
  applied: number;
  operations: Operation[];
  missing_ids?: Id[];
  text: string;
  runs: [string, string[]][];
}

const SYNC_TIMEOUT_MS = 10_000;

/**
 * Exchange CRDT operations with the backend.
 *
 * Uses AbortController instead of AbortSignal.any()
 * and AbortSignal.timeout() for broader browser support.
 */
export async function exchangeOperations(
  replicaId: string,
  operations: Operation[],
  signal: AbortSignal,
  knownIds?: Id[]
): Promise<SyncResponse> {
  const controller = new AbortController();

  const abortRequest = () => {
    controller.abort();
  };

  // Forward cancellation from the caller.

  if (signal.aborted) {
    controller.abort();
  } else {
    signal.addEventListener(
      "abort",
      abortRequest,
      { once: true }
    );
  }

  // Apply an independent synchronization timeout.

  const timeout = setTimeout(() => {
    controller.abort();
  }, SYNC_TIMEOUT_MS);

  try {
    const response = await fetch("/api/sync", {
      method: "POST",

      headers: {
        "Content-Type": "application/json",
        "X-Session-Id": replicaId,
      },

      body: JSON.stringify({
        operations,
        known_ids: knownIds,
      }),

      cache: "no-store",

      signal: controller.signal,
    });

    if (!response.ok) {
      throw new Error(
        `Synchronization failed: ${response.status}`
      );
    }

    const result =
      (await response.json()) as SyncResponse;

    if (
      result.ok !== true ||
      !Array.isArray(result.operations) ||
      typeof result.node !== "string" ||
      typeof result.region !== "string"
    ) {
      throw new Error(
        "Invalid synchronization response"
      );
    }

    if (knownIds !== undefined) {
      const requested = new Set(
        knownIds.map(id => JSON.stringify(id))
      );

      if (
        !Array.isArray(result.missing_ids) ||
        result.missing_ids.some(
          id => !requested.has(JSON.stringify(id))
        )
      ) {
        throw new Error("Invalid synchronization inventory");
      }
    }

    return result;
  } finally {
    // Prevent accumulated timers and event listeners.

    clearTimeout(timeout);

    signal.removeEventListener(
      "abort",
      abortRequest
    );
  }
}

export function planExchange(
  operations: Operation[],
  confirmed: Set<string>
) {
  return {
    knownIds: operations.map(op => op.id),

    outgoing: operations.filter(
      op => !confirmed.has(JSON.stringify(op.id))
    ),
  };
}

export function confirmedAfterExchange(
  snapshot: Operation[],
  result: SyncResponse
): Set<string> {
  if (!Array.isArray(result.missing_ids)) {
    throw new Error("Missing server inventory");
  }

  const missing = new Set(
    result.missing_ids.map(id => JSON.stringify(id))
  );

  const confirmed = new Set(
    snapshot
      .map(op => JSON.stringify(op.id))
      .filter(id => !missing.has(id))
  );

  for (const op of result.operations) {
    confirmed.add(JSON.stringify(op.id));
  }

  return confirmed;
}
