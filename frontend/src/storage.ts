import type { Operation } from "./crdt";
import type { UndoHistory } from "./undo";

const DATABASE_NAME = "syncwrite-db";
const DATABASE_VERSION = 1;
const STORE_NAME = "documents";
const DOCUMENT_KEY = "main-document";

export interface StoredDocument {
  schemaVersion: 1;
  replicaId: string;
  title: string;
  operations: Operation[];
  undoHistory: ReturnType<UndoHistory["snapshot"]>;
  savedAt: string;
}

let databasePromise: Promise<IDBDatabase> | undefined;

function openDatabase(): Promise<IDBDatabase> {
  if (databasePromise) {
    return databasePromise;
  }

  let abandoned = false;

  const attempt = new Promise<IDBDatabase>((resolve, reject) => {
    const request = indexedDB.open(
      DATABASE_NAME,
      DATABASE_VERSION
    );

    request.onupgradeneeded = () => {
      const db = request.result;

      if (!db.objectStoreNames.contains(STORE_NAME)) {
        db.createObjectStore(STORE_NAME);
      }
    };

    request.onsuccess = () => {
      const db = request.result;

      if (abandoned) {
        db.close();
        return;
      }

      db.onversionchange = () => {
        db.close();

        if (databasePromise === attempt) {
          databasePromise = undefined;
        }
      };

      db.onclose = () => {
        if (databasePromise === attempt) {
          databasePromise = undefined;
        }
      };

      resolve(db);
    };

    request.onerror = () => {
      abandoned = true;

      reject(
        request.error ||
        new Error("IndexedDB open failed")
      );
    };

    request.onblocked = () => {
      abandoned = true;

      reject(
        new Error("IndexedDB upgrade is blocked")
      );
    };
  });

  databasePromise = attempt;

  // Allow later operations to retry after a failed open.

  void attempt.catch(() => {
    if (databasePromise === attempt) {
      databasePromise = undefined;
    }
  });

  return attempt;
}

export async function loadDocument():
Promise<StoredDocument | undefined> {
  const db = await openDatabase();

  return new Promise((resolve, reject) => {
    const transaction = db.transaction(
      STORE_NAME,
      "readonly"
    );

    const store = transaction.objectStore(
      STORE_NAME
    );

    const request = store.get(DOCUMENT_KEY);

    request.onsuccess = () => {
      resolve(
        request.result as
          | StoredDocument
          | undefined
      );
    };

    request.onerror = () => {
      reject(request.error);
    };
  });
}

export async function saveDocument(
  document: StoredDocument
): Promise<void> {
  const db = await openDatabase();

  return new Promise((resolve, reject) => {
    const transaction = db.transaction(
      STORE_NAME,
      "readwrite",
      { durability: "strict" }
    );

    const store = transaction.objectStore(
      STORE_NAME
    );

    store.put(document, DOCUMENT_KEY);

    transaction.oncomplete = () => {
      resolve();
    };

    transaction.onerror = () => {
      reject(transaction.error);
    };

    transaction.onabort = () => {
      reject(
        transaction.error ||
        new Error("Save transaction aborted")
      );
    };
  });
}

export function createDocument(): StoredDocument {
  return {
    schemaVersion: 1,
    replicaId: crypto.randomUUID(),
    title: "Untitled document",
    operations: [],
    undoHistory: [],
    savedAt: new Date().toISOString(),
  };
}