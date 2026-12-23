import test from "node:test";
import assert from "node:assert/strict";

import { exchangeOperations } from "../src/sync.ts";

test("Successful synchronization response", async (t) => {
  const expected = {
    ok: true,
    node: "node1",
    region: "region-a",
    received: 0,
    applied: 0,
    operations: [],
    text: "",
    runs: [],
  };

  t.mock.method(globalThis, "fetch", async () => {
    return new Response(
      JSON.stringify(expected),
      {
        status: 200,
        headers: {
          "Content-Type": "application/json",
        },
      }
    );
  });

  const controller = new AbortController();

  const result = await exchangeOperations(
    "test-user",
    [],
    controller.signal
  );

  assert.deepEqual(result, expected);
});


test("Invalid synchronization response is rejected", async (t) => {
  t.mock.method(globalThis, "fetch", async () => {
    return new Response(
      JSON.stringify({ ok: true }),
      { status: 200 }
    );
  });

  const controller = new AbortController();

  await assert.rejects(
    exchangeOperations(
      "test-user",
      [],
      controller.signal
    ),
    /Invalid synchronization response/
  );
});


test("HTTP errors are handled correctly", async (t) => {
  t.mock.method(globalThis, "fetch", async () => {
    return new Response(
      "Service unavailable",
      { status: 503 }
    );
  });

  const controller = new AbortController();

  await assert.rejects(
    exchangeOperations(
      "test-user",
      [],
      controller.signal
    ),
    /Synchronization failed: 503/
  );
});


test("Caller cancellation aborts synchronization", async (t) => {
  t.mock.method(
    globalThis,
    "fetch",
    async (_input, options) => {
      const signal = options?.signal;

      return new Promise<Response>((_resolve, reject) => {
        const abort = () => {
          reject(new Error("Request aborted"));
        };

        if (signal?.aborted) {
          abort();
          return;
        }

        signal?.addEventListener(
          "abort",
          abort,
          { once: true }
        );
      });
    }
  );

  const controller = new AbortController();

  const request = exchangeOperations(
    "test-user",
    [],
    controller.signal
  );

  controller.abort();

  await assert.rejects(
    request,
    /Request aborted/
  );
});