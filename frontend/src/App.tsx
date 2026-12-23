import {
  useRef,
  useState,
  useEffect,
  useCallback,
} from "react";

import { BrowserCRDT } from "./crdt";
import type { Mark, RichRun } from "./crdt";

import { UndoHistory } from "./undo";

import { saveDocument } from "./storage";
import type { StoredDocument } from "./storage";

import {
  exchangeOperations,
  planExchange,
  confirmedAfterExchange,
} from "./sync";
import ReplicaDashboard from "./ReplicaDashboard";
import "./App.css";

// =========================================
// APPLICATION TYPES
// =========================================

interface DocumentView {
  text: string;
  runs: RichRun[];
  operations: number;
}

interface AppProps {
  initialDocument: StoredDocument;
}

function App({ initialDocument }: AppProps) {

  // =======================================
  // RESTORE CRDT ENGINE
  // =======================================

  const [crdt] = useState(() => {
    const engine = new BrowserCRDT(
      initialDocument.replicaId
    );

    engine.merge(initialDocument.operations);

    return engine;
  });

  // =======================================
  // RESTORE UNDO HISTORY
  // =======================================

  const [history] = useState(() => {
    const undo = new UndoHistory();

    undo.restore(initialDocument.undoHistory);

    return undo;
  });

  const [undoDepth, setUndoDepth] = useState(
    history.depth
  );

  // =======================================
  // DOCUMENT STATE
  // =======================================

  const [title, setTitleState] = useState(
    initialDocument.title
  );

  const titleRef = useRef(initialDocument.title);

  const setTitle = useCallback((nextTitle: string) => {
    titleRef.current = nextTitle;
    setTitleState(nextTitle);
  }, []);

  const [view, setView] = useState<DocumentView>(
    () => ({
      text: crdt.text(),
      runs: crdt.runs(),
      operations: crdt.getOps().length,
    })
  );

  const [status, setStatus] = useState(
    "Local document loaded"
  );

  const [saveStatus, setSaveStatus] = useState(
    "Saved locally"
  );

  const saveSequence = useRef(0);

  const [syncEnabled, setSyncEnabled] = useState(
    () => localStorage.getItem(
      "syncwrite-sync-enabled"
    ) === "true"
  );

  const [syncState, setSyncState] = useState(
    "Waiting for connection"
  );

  const [syncNode, setSyncNode] = useState("-");

  const [syncRegion, setSyncRegion] = useState("-");

  const [confirmedIds, setConfirmedIds] =
    useState<Set<string>>(() => new Set());

  const [lastSync, setLastSync] = useState(
    "Not synchronized yet"
  );

  const [syncError, setSyncError] = useState("");

  const editorRef = useRef<HTMLTextAreaElement>(null);

  // =======================================
  // INDEXEDDB PERSISTENT STORAGE
  // =======================================

  const persistDocument = useCallback(
    (documentTitle: string) => {
    const sequence = ++saveSequence.current;

    setSaveStatus("Saving...");

    const snapshot: StoredDocument = {
      schemaVersion: 1,

      replicaId: crdt.replicaId,

      title: documentTitle,

      operations: crdt.getOps(),

      undoHistory: history.snapshot(),

      savedAt: new Date().toISOString(),
    };

    void saveDocument(snapshot)
      .then(() => {
        if (sequence === saveSequence.current) {
          setSaveStatus("Saved locally");
        }
      })

      .catch((error) => {
        console.error(
          "IndexedDB save failed",
          error
        );

        if (sequence === saveSequence.current) {
          setSaveStatus("Save failed");
        }
      });
  }, [crdt, history]);

  // =======================================
  // REFRESH DOCUMENT VIEW
  // =======================================

  const refreshDocument = useCallback(() => {
    setView({
      text: crdt.text(),

      runs: crdt.runs(),

      operations: crdt.getOps().length,
    });

    setUndoDepth(history.depth);

    persistDocument(titleRef.current);
  }, [crdt, history, persistDocument]);

  // =======================================
  // CRDT TEXT EDITING
  // =======================================

  useEffect(() => {
    if (!syncEnabled) return;

    let stopped = false;
    let timer = 0;

    const controller = new AbortController();

    let confirmed = new Set<string>();

    async function synchronize() {
      try {
        const snapshot = crdt.getOps();

        const plan = planExchange(
          snapshot,
          confirmed
        );

        const result = await exchangeOperations(
          crdt.replicaId,
          plan.outgoing,
          controller.signal,
          plan.knownIds
        );

        if (stopped) return;

        const before = crdt.getOps().length;

        // Merge remote operations into the local engine.
        // Never overwrite the entire document.

        crdt.merge(result.operations);

        if (crdt.getOps().length !== before) {
          refreshDocument();
        }

        confirmed = confirmedAfterExchange(
          snapshot,
          result
        );

        setConfirmedIds(confirmed);

        setSyncNode(result.node);

        setSyncRegion(result.region);

        setSyncState("Connected");

        setSyncError("");

        setLastSync(
          new Date().toLocaleTimeString()
        );

      } catch (error) {
        if (!stopped) {
          setSyncState("Unavailable");

          setSyncError(String(error));
        }
      } finally {
        if (!stopped) {
          timer = window.setTimeout(
            () => void synchronize(),
            2000
          );
        }
      }
    }

    timer = window.setTimeout(
      () => void synchronize(),
      0
    );

    return () => {
      stopped = true;

      window.clearTimeout(timer);

      controller.abort();
    };

  }, [syncEnabled, crdt, refreshDocument]);


  function toggleSynchronization() {
    const next = !syncEnabled;

    setSyncEnabled(next);

    localStorage.setItem(
      "syncwrite-sync-enabled",
      String(next)
    );

    setSyncState(
      next ? "Connecting" : "Paused"
    );

    setSyncError("");

    setStatus(
      next
        ? "Synchronization enabled"
        : "Offline mode enabled"
    );
  }


  function updateDocument(nextText: string) {
    const previous = Array.from(crdt.text());

    const next = Array.from(nextText);

    let start = 0;

    while (
      start < previous.length &&
      start < next.length &&
      previous[start] === next[start]
    ) {
      start++;
    }

    let oldEnd = previous.length;

    let newEnd = next.length;

    while (
      oldEnd > start &&
      newEnd > start &&
      previous[oldEnd - 1] === next[newEnd - 1]
    ) {
      oldEnd--;

      newEnd--;
    }

    // Capture the entire editing action
    // as one undo group.

    history.capture(crdt, () => {
      if (oldEnd > start) {
        crdt.delete(start, oldEnd);
      }

      const insertedText = next
        .slice(start, newEnd)
        .join("");

      if (insertedText.length > 0) {
        crdt.insert(start, insertedText);
      }
    });

    refreshDocument();

    setStatus("Changes applied to local CRDT");
  }

  // =======================================
  // TEXT SELECTION
  // =======================================

  function getSelection() {
    const editor = editorRef.current;

    if (!editor) return null;

    const start = Array.from(
      editor.value.slice(
        0,
        editor.selectionStart
      )
    ).length;

    const end = Array.from(
      editor.value.slice(
        0,
        editor.selectionEnd
      )
    ).length;

    if (start === end) {
      setStatus(
        "Select some text to apply formatting"
      );

      return null;
    }

    return { start, end };
  }

  // =======================================
  // RICH-TEXT FORMATTING
  // =======================================

  function applyFormatting(mark: Mark) {
    const selection = getSelection();

    if (!selection) return;

    history.capture(crdt, () => {
      crdt.format(
        selection.start,
        selection.end,
        mark,
        true
      );
    });

    refreshDocument();

    setStatus(`${mark} formatting applied`);

    editorRef.current?.focus();
  }

  // =======================================
  // CLEAR FORMATTING
  // =======================================

  function clearFormatting() {
    const selection = getSelection();

    if (!selection) return;

    history.capture(crdt, () => {
      crdt.format(
        selection.start,
        selection.end,
        "bold",
        false
      );

      crdt.format(
        selection.start,
        selection.end,
        "italic",
        false
      );
    });

    refreshDocument();

    setStatus("Formatting cleared");

    editorRef.current?.focus();
  }

  // =======================================
  // PER-USER CRDT UNDO
  // =======================================

  function undoDocument() {
    if (history.depth === 0) {
      setStatus("No local changes to undo");

      return;
    }

    const operations = history.undo(crdt);

    refreshDocument();

    setStatus(
      operations.length > 0
        ? "Last local action undone"
        : "Undo skipped: no applicable changes"
    );
  }

  // =======================================
  // EXPORT DOCUMENT
  // =======================================

  function exportDocument() {
    const file = new Blob([crdt.text()], {
      type: "text/plain;charset=utf-8",
    });

    const url = URL.createObjectURL(file);

    const link = document.createElement("a");

    link.href = url;

    link.download = `${title || "document"}.txt`;

    link.click();

    URL.revokeObjectURL(url);

    setStatus("Document exported as plain text");
  }

  // =======================================
  // DOCUMENT STATISTICS
  // =======================================

  const words = view.text.trim()
    ? view.text.trim().split(/\s+/).length
    : 0;

  const characters = Array.from(view.text).length;

  const pendingOps = crdt.getOps().filter(
    op => !confirmedIds.has(
      JSON.stringify(op.id)
    )
  ).length;

  const connected =
    syncEnabled && syncState === "Connected";

  // =======================================
  // USER INTERFACE
  // =======================================

  return (
    <div className="application">

      {/* TOP NAVIGATION BAR */}

      <header className="topbar">

        <div className="brand">

          <div className="logo">S</div>

          <div>

            <h1>SyncWrite</h1>

            <span>
              Distributed document workspace
            </span>

          </div>

        </div>

        <div className="topbar-actions">

          <span
            className={
              connected
                ? "connection-badge"
                : "connection-badge offline-badge"
            }
          >
            <span
              className={
                connected
                  ? "status-dot"
                  : "status-dot offline-dot"
              }
            />

            {connected
              ? pendingOps > 0
                ? "Changes pending"
                : "Online"
              : !syncEnabled
                ? "Offline mode"
                : syncState}
          </span>

          <button
            className="connection-button"
            onClick={toggleSynchronization}
          >
            {syncEnabled
              ? "Work offline"
              : "Go online"}
          </button>

          <button
            className="primary-button"
            onClick={exportDocument}
          >
            Export document
          </button>

        </div>

      </header>

      <div className="workspace">

        {/* LEFT SIDEBAR */}

        <aside className="sidebar">

          <div className="section-label">
            WORKSPACE
          </div>

          <div className="navigation-active">

            <span>▤</span>

            Document editor

          </div>

          <div className="sidebar-divider" />

          {/* DOCUMENT STATISTICS */}

          <div className="section-label">
            DOCUMENT STATISTICS
          </div>

          <div className="stat-card">

            <span>Words</span>

            <strong>{words}</strong>

          </div>

          <div className="stat-card">

            <span>Characters</span>

            <strong>{characters}</strong>

          </div>

          <div className="stat-card">

            <span>CRDT operations</span>

            <strong>{view.operations}</strong>

          </div>

          <div className="stat-card">

            <span>Unconfirmed operations</span>

            <strong>{pendingOps}</strong>

          </div>

          <div className="stat-card">

            <span>Undo history</span>

            <strong>{undoDepth}</strong>

          </div>

          <div className="sidebar-divider" />

          {/* SYSTEM STATUS */}

          <div className="section-label">
            SYSTEM STATUS
          </div>

          <div className="system-item">

            <span>CRDT engine</span>

            <span className="green-text">
              Active
            </span>

          </div>

          <div className="system-item">

            <span>Undo engine</span>

            <span className="green-text">
              Active
            </span>

          </div>

          <div className="system-item">

            <span>Backend sync</span>

            <span
              className={
                connected
                  ? "green-text"
                  : "muted"
              }
              title={syncError}
            >
              {syncEnabled
                ? syncState
                : "Paused"}
            </span>

          </div>

          <div className="system-item">

            <span>Local persistence</span>

            <span
              className={
                saveStatus === "Saved locally"
                  ? "green-text"
                  : saveStatus === "Save failed"
                    ? "error-text"
                    : "muted"
              }
            >
              {saveStatus}
            </span>

          </div>

          <div className="sidebar-divider" />

          {/* REPLICA IDENTITY */}

          <div className="section-label">
            CONNECTED BACKEND
          </div>

          <div className="system-item">
            <span>Replica</span>
            <strong>
              {connected ? syncNode : "-"}
            </strong>
          </div>

          <div className="system-item">
            <span>Region</span>
            <strong>
              {connected ? syncRegion : "-"}
            </strong>
          </div>

          <div className="system-item">
            <span>Last sync</span>
            <small>{lastSync}</small>
          </div>

          <div className="sidebar-divider" />

          <div className="section-label">
            REPLICA IDENTITY
          </div>

          <div className="replica-card">

            <span>Browser replica ID</span>

            <code title={crdt.replicaId}>
              {crdt.replicaId.slice(0, 12)}...
            </code>

          </div>

          <div className="sidebar-divider" />

          {/* PROJECT TEAM */}

          <div className="section-label">
            PROJECT TEAM
          </div>

          <div className="team-member">

            <div className="avatar blue">
              MR
            </div>

            <div>

              <strong>Muhammad Rehan</strong>

              <small>
                230638 · CRDT Engine
              </small>

            </div>

          </div>

          <div className="team-member">

            <div className="avatar green">
              SK
            </div>

            <div>

              <strong>Sherdil Khan</strong>

              <small>
                230610 · Backend
              </small>

            </div>

          </div>

          <div className="team-member">

            <div className="avatar purple">
              AH
            </div>

            <div>

              <strong>Ali Hamza</strong>

              <small>
                230666 · Frontend
              </small>

            </div>

          </div>

        </aside>

        {/* MAIN WORKSPACE */}

        <main className="main">

          <div className="document-header">

            <div>

              <div className="document-category">

                My workspace / Documents

              </div>

              <input
                className="document-title"
                value={title}
                aria-label="Document title"
                onChange={(event) => {
                  const nextTitle =
                    event.target.value;

                  setTitle(nextTitle);

                  persistDocument(nextTitle);
                }}
              />

              <p className="subtitle">

                Sequence CRDT collaborative editor

              </p>

            </div>

            <div className="engine-badge">

              RGA Engine

            </div>

          </div>

          {/* EDITOR CONTAINER */}

          <div className="editor-container">

            {/* FORMATTING TOOLBAR */}

            <div className="toolbar">

              <button
                className="format-button undo-button"
                title="Undo last local action (Ctrl+Z)"
                disabled={undoDepth === 0}
                onMouseDown={(e) =>
                  e.preventDefault()
                }
                onClick={undoDocument}
              >
                ↶ Undo
              </button>

              <div className="toolbar-divider" />

              <button
                className="format-button bold-button"
                title="Apply bold"
                aria-label="Apply bold"
                onMouseDown={(e) =>
                  e.preventDefault()
                }
                onClick={() =>
                  applyFormatting("bold")
                }
              >
                B
              </button>

              <button
                className="format-button italic-button"
                title="Apply italic"
                aria-label="Apply italic"
                onMouseDown={(e) =>
                  e.preventDefault()
                }
                onClick={() =>
                  applyFormatting("italic")
                }
              >
                I
              </button>

              <div className="toolbar-divider" />

              <button
                className="format-button"
                onMouseDown={(e) =>
                  e.preventDefault()
                }
                onClick={clearFormatting}
              >
                Clear formatting
              </button>

              <span className="toolbar-hint">

                Select text to apply formatting

              </span>

            </div>

            {/* SPLIT DOCUMENT EDITOR */}

            <div className="editor-grid">

              {/* DOCUMENT INPUT */}

              <section className="editor-panel">

                <div className="panel-header">

                  <span>Document editor</span>

                  <span className="panel-label">
                    INPUT
                  </span>

                </div>

                <textarea
                  ref={editorRef}
                  className="document-editor"
                  aria-label="Document editor"
                  value={view.text}
                  spellCheck={false}
                  placeholder="Start writing your document..."
                  onChange={(event) =>
                    updateDocument(
                      event.target.value
                    )
                  }
                  onKeyDown={(event) => {
                    const modifier =
                      event.ctrlKey ||
                      event.metaKey;

                    const key =
                      event.key.toLowerCase();

                    if (modifier && key === "z") {
                      event.preventDefault();

                      if (event.shiftKey) {
                        setStatus(
                          "Redo is not implemented yet"
                        );
                      } else {
                        undoDocument();
                      }
                    }

                    if (modifier && key === "y") {
                      event.preventDefault();

                      setStatus(
                        "Redo is not implemented yet"
                      );
                    }
                  }}
                />

              </section>

              {/* RICH-TEXT PREVIEW */}

              <section className="editor-panel">

                <div className="panel-header">

                  <span>Rich-text preview</span>

                  <span className="panel-label">
                    CRDT OUTPUT
                  </span>

                </div>

                <div className="document-preview">

                  {view.runs.length === 0 && (
                    <span className="placeholder">

                      Your formatted document
                      will appear here.

                    </span>
                  )}

                  {view.runs.map((run, index) => (
                    <span
                      key={index}
                      style={{
                        fontWeight: run.bold
                          ? 700
                          : 400,

                        fontStyle: run.italic
                          ? "italic"
                          : "normal",
                      }}
                    >
                      {run.text}
                    </span>
                  ))}

                </div>

              </section>

            </div>

            {/* EDITOR STATUS BAR */}

            <div className="editor-footer">

              <span>

                <span className="status-dot" />

                {status}

              </span>

              <span
                aria-live="polite"
                className={
                  saveStatus === "Save failed"
                    ? "error-text"
                    : ""
                }
              >
                {saveStatus} · {words} words ·
                {" "}{view.operations} operations
              </span>

            </div>

          </div>

          {/* LOCAL STORAGE INFORMATION */}

          <ReplicaDashboard enabled={syncEnabled} />

          <div className="information-card">

            <div className="information-icon">
              i
            </div>

            <div>

              <strong>
                Local-first editing
              </strong>

              <p>

                Every insertion, deletion and
                formatting change is represented
                as an operation in the custom
                sequence CRDT engine.

                Undo generates compensating
                operations instead of replacing
                the entire document.

                Document operations, replica identity
                and undo history are stored locally
                using IndexedDB.

                Enable online mode to exchange operations
                with the distributed backend.

                If the backend becomes unavailable,
                local editing continues and
                synchronization retries automatically.

              </p>

            </div>

          </div>

        </main>

      </div>

      {/* APPLICATION FOOTER */}

      <footer className="application-footer">

        <span>

          SyncWrite · Cloud Computing CEP

        </span>

        <span>

          Air University Islamabad

        </span>

      </footer>

    </div>
  );
}

export default App;