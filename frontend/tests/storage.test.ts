import test from "node:test";
import assert from "node:assert/strict";

import { loadDocument } from "../src/storage.ts";

type FakeRequest = {
  onsuccess?: () => void;
  onerror?: () => void;
  error?: Error;
  result?: unknown;
};

test("IndexedDB retries after a failed open", async () => {
  let attempts = 0;

  const original = Object.getOwnPropertyDescriptor(
    globalThis,
    "indexedDB"
  );

  const database = {
    close() {},

    transaction() {
      return {
        objectStore() {
          return {
            get() {
              const request: FakeRequest = {
                result: undefined,
              };

              queueMicrotask(() => {
                request.onsuccess?.();
              });

              return request;
            },
          };
        },
      };
    },
  };

  const fakeIndexedDB = {
    open() {
      attempts++;

      const request: FakeRequest = {};

      if (attempts === 1) {
        request.error = new Error(
          "Temporary database failure"
        );

        queueMicrotask(() => {
          request.onerror?.();
        });
      } else {
        request.result = database;

        queueMicrotask(() => {
          request.onsuccess?.();
        });
      }

      return request;
    },
  };

  Object.defineProperty(
    globalThis,
    "indexedDB",
    {
      configurable: true,
      writable: true,
      value: fakeIndexedDB,
    }
  );

  try {
    await assert.rejects(
      loadDocument(),
      /Temporary database failure/
    );

    const recovered = await loadDocument();

    assert.equal(recovered, undefined);
    assert.equal(attempts, 2);

    await loadDocument();

    assert.equal(attempts, 2);

  } finally {
    if (original) {
      Object.defineProperty(
        globalThis,
        "indexedDB",
        original
      );
    } else {
      Reflect.deleteProperty(
        globalThis,
        "indexedDB"
      );
    }
  }
});