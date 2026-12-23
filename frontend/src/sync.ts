import type { Operation } from "./crdt";

export interface SyncResponse {
  ok: boolean;
  node: string;
  region: string;
  received: number;
  applied: number;
  operations: Operation[];
  text: string;
  runs: [string, string[]][];
}

export async function exchangeOperations(
  replicaId: string,
  operations: Operation[],
  signal: AbortSignal
): Promise<SyncResponse> {

  const response = await fetch("/api/sync", {
    method: "POST",

    headers: {
      "Content-Type": "application/json",
      "X-Session-Id": replicaId,
    },

    body: JSON.stringify({
      operations,
    }),

    cache: "no-store",

    signal: AbortSignal.any([
      signal,
      AbortSignal.timeout(10_000),
    ]),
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

  return result;
}