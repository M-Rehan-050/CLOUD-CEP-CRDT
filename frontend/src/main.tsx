import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import App from "./App";

import {
  loadDocument,
  saveDocument,
  createDocument,
} from "./storage";

import "./index.css";

const root = createRoot(
  document.getElementById("root")!
);

function showMessage(
  title: string,
  message: string
) {
  root.render(
    <div
      style={{
        maxWidth: "600px",
        margin: "100px auto",
        padding: "30px",
        borderRadius: "16px",
        background: "white",
      }}
    >
      <h1>{title}</h1>

      <p>{message}</p>

      <button
        onClick={() => window.location.reload()}
        style={{
          padding: "12px 20px",
          background: "#4f46e5",
          color: "white",
          border: "none",
          borderRadius: "8px",
          cursor: "pointer",
        }}
      >
        Retry
      </button>
    </div>
  );
}

async function startApplication() {
  try {
    if (!navigator.locks) {
      throw new Error(
        "Web Locks API is unavailable. Open SyncWrite in a supported browser on localhost or HTTPS."
      );
    }

    await navigator.locks.request(
      "syncwrite-main-editor",
      { ifAvailable: true },
      async (lock) => {
        if (!lock) {
          showMessage(
            "SyncWrite is already open",
            "Close the other SyncWrite tab in this browser profile, then retry."
          );

          return;
        }

        let document = await loadDocument();

        if (!document) {
          document = createDocument();

          await saveDocument(document);
        }

        root.render(
          <StrictMode>
            <App initialDocument={document} />
          </StrictMode>
        );

        // Retain exclusive access to this editor.

        await new Promise<void>(() => {
          // Deliberately remains pending.
        });
      }
    );
  } catch (error) {
    showMessage(
      "Unable to open SyncWrite",
      String(error)
    );
  }
}

void startApplication();
// =========================================
// REGISTER PRODUCTION SERVICE WORKER
// =========================================

if (
  import.meta.env.PROD &&
  "serviceWorker" in navigator
) {
  navigator.serviceWorker
    .register("/sw.js")
    .then((registration) => {
      console.log(
        "SyncWrite service worker registered",
        registration.scope
      );
    })
    .catch((error) => {
      console.error(
        "Service worker registration failed",
        error
      );
    });
}
