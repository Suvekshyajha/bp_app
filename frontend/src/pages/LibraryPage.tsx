import { useRef, useState } from "react";
import { ask } from "../services/confirm";
import { Link } from "react-router-dom";
import { UnauthorizedError, fetchOriginal } from "../api";
import type { DocumentInfo } from "../types";
import { useDocuments } from "../hooks/useDocuments";
import { LIBRARY_TABS, filterDocuments, type LibraryTab } from "../components/libraryFilter";
import {
  STATUS_LABELS,
  describeDocumentError,
  describeProgress,
  isBusy,
} from "../components/documentStatus";
import { ACCEPTED_EXTENSIONS, IMAGE_EXTENSIONS, MAX_TOTAL_MB } from "../services/documentLimits";
import { FileIcon, SearchIcon, TrashIcon, UploadIcon } from "../components/Icons";
import { makeCardsLink } from "../components/study/makeLink";
import { MoveToSpace } from "../components/MoveToSpace";
import { useSpace } from "../hooks/useSpace";
import { WorkspaceShell } from "../components/WorkspaceShell";

// How long a downloaded file stays readable for the tab or the download
const KEEP_URL_MS = 60_000;

// The short label and colour of a file's tile
function fileKind(filename: string): string {
  const extension = filename.slice(filename.lastIndexOf(".") + 1).toLowerCase();
  if (IMAGE_EXTENSIONS.includes("." + extension)) return "image";
  return ["pdf", "docx", "txt", "md"].includes(extension) ? extension : "file";
}

function sizeText(bytes: number): string {
  if (bytes < 1024 * 1024) return Math.max(1, Math.round(bytes / 1024)) + " KB";
  return (bytes / 1024 / 1024).toFixed(1) + " MB";
}

// Where a document that is still being prepared has got to
function ProcessingBar({ item }: { item: DocumentInfo }) {
  const progress = describeProgress(item.status, item.stage);

  return (
    <div className="lib-progress">
      <div
        className="lib-bar"
        role="progressbar"
        aria-label={"Processing " + item.filename}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={progress.percent}
        aria-valuetext={progress.label}
      >
        <span style={{ width: progress.percent + "%" }} />
      </div>
      <span className="doc-hint">{progress.label}…</span>
    </div>
  );
}

export function LibraryPage({ onLogout, displayName = "" }: { onLogout: () => void; displayName?: string }) {
  const {
    documents: allDocuments, status, uploading, uploadProgress, uploadName,
    error, upload, remove, setSpace, refresh, dismissError,
  } = useDocuments(onLogout);
  const { active } = useSpace();
  const documents = active ? allDocuments.filter((d) => d.spaceId === active) : allDocuments;
  const sentPercent = Math.round((uploadProgress ?? 0) * 100);
  const [tab, setTab] = useState<LibraryTab>("recent");
  const [query, setQuery] = useState("");
  const [openError, setOpenError] = useState<string | null>(null);
  const pickerRef = useRef<HTMLInputElement>(null);

  const shown = filterDocuments(documents, tab, query);
  // The storage limit is for the whole library, whatever the space
  const usedBytes = allDocuments.reduce((sum, d) => sum + (d.sizeBytes ?? 0), 0);
  const usedText = usedBytes ? sizeText(usedBytes) : "0 MB";
  const usedPercent = Math.min(100, Math.round((usedBytes / 1024 / 1024 / MAX_TOTAL_MB) * 100));
  // A few KB are far below 1%: any stored file still fills a visible bit
  const barPercent = usedBytes ? Math.max(2, usedPercent) : 0;
  const problem = error ?? openError;

  async function openOriginal(item: DocumentInfo) {
    const isPdf = item.filename.toLowerCase().endsWith(".pdf");
    // The tab is opened during the click, or the browser blocks it
    const viewer = isPdf ? window.open("", "_blank") : null;
    setOpenError(null);

    try {
      const blob = await fetchOriginal(item.id);
      // Only a PDF is ever shown in the browser, and always as a PDF
      const url = URL.createObjectURL(
        new Blob([blob], { type: isPdf ? "application/pdf" : "application/octet-stream" }),
      );

      if (viewer) {
        viewer.opener = null;
        viewer.location.href = url;
      } else {
        const link = document.createElement("a");
        link.href = url;
        link.download = item.filename;
        link.click();
      }

      window.setTimeout(() => URL.revokeObjectURL(url), KEEP_URL_MS);
    } catch (failure) {
      viewer?.close();
      if (failure instanceof UnauthorizedError) {
        onLogout();
        return;
      }
      setOpenError(failure instanceof Error ? failure.message : "The file could not be opened.");
    }
  }

  const emptyText =
    tab === "image"
      ? "No pictures here yet."
      : query.trim()
        ? "No documents match your search."
        : active ? "No documents in this space yet." : "No documents here yet.";

  return (
    <WorkspaceShell current="library" title="Library" displayName={displayName} onLogout={onLogout}>
      <main className="library-page">
        <div className="lib-inner">

          <header className="lib-head">
            <div>
              <h1>Library</h1>
              <p>Everything you have uploaded, in one place.</p>
            </div>
            {status === "ready" && (
              <p className="lib-summary">
                <span>{active ? "This space" : "Your library"}</span>
                <strong>{documents.length === 1 ? "1 document" : documents.length + " documents"}</strong>
              </p>
            )}
          </header>

          <div className="lib-toolbar">
            <div className="lib-search-wrap">
              <SearchIcon />
              <input name="library-search"
                type="search"
                className="lib-search"
                aria-label="Search your documents by name"
                placeholder="Search by file name"
                value={query}
                onChange={(event) => setQuery(event.target.value)}
              />
            </div>
            <input name="library-upload"
              ref={pickerRef}
              className="sr-only"
              type="file"
              aria-label="Upload a file"
              accept={ACCEPTED_EXTENSIONS.join(",")}
              tabIndex={-1}
              onChange={(event) => {
                const file = event.target.files?.[0];
                event.target.value = "";
                if (file) void upload(file, active);
              }}
            />
            <button
              type="button"
              className="lib-upload"
              disabled={uploading}
              onClick={() => pickerRef.current?.click()}
            >
              <UploadIcon />
              {uploading ? (sentPercent > 0 && sentPercent < 100 ? "Uploading " + sentPercent + "%" : "Uploading…") : "Upload"}
            </button>
          </div>

          {problem && (
            <p className="doc-error" role="alert">
              <span>{problem}</span>
              <button
                type="button"
                className="doc-link"
                onClick={() => {
                  dismissError();
                  setOpenError(null);
                }}
              >
                Dismiss
              </button>
            </p>
          )}

          <div className="lib-body">
            <section className="lib-rail" aria-labelledby="lib-browse">
              <h2 id="lib-browse">Browse library</h2>
              <div className="lib-tabs" role="tablist" aria-label="Kinds of documents">
                {LIBRARY_TABS.map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    role="tab"
                    aria-label={item.label}
                    aria-selected={tab === item.id}
                    className={"lib-tab" + (tab === item.id ? " is-active" : "")}
                    onClick={() => setTab(item.id)}
                  >
                    {item.label}
                    <span className="lib-count" data-testid="count">
                      {filterDocuments(documents, item.id, "").length}
                    </span>
                  </button>
                ))}
              </div>
            </section>

            <section className="lib-panel" aria-labelledby="lib-recent">
              <div className="lib-section">
                <h2 id="lib-recent">Recent files</h2>
                {status === "ready" && <span>{shown.length === 1 ? "1 file" : shown.length + " files"}</span>}
              </div>

              {uploading && (
                <div className="lib-sending" role="status">
                  <div className="lib-sending-row">
                    <span className="doc-spinner" aria-hidden="true" />
                    <span className="lib-name" title={uploadName ?? ""}>{uploadName}</span>
                    <span className="lib-sending-pct">
                      {sentPercent < 100 ? sentPercent + "%" : "Saving…"}
                    </span>
                  </div>
                  <div
                    className="lib-bar"
                    role="progressbar"
                    aria-label="Upload progress"
                    aria-valuemin={0}
                    aria-valuemax={100}
                    aria-valuenow={sentPercent}
                  >
                    <span style={{ width: sentPercent + "%" }} />
                  </div>
                </div>
              )}

              {status === "loading" && <p className="lib-loading">Loading…</p>}

              {status === "error" && (
                <p className="doc-error" role="alert">
                  <span>Could not load your documents.</span>
                  <button type="button" className="doc-link" onClick={() => void refresh()}>Try again</button>
                </p>
              )}

              {status === "ready" && shown.length === 0 && (
                <div className="lib-empty">
                  <span className="lib-empty-icon" aria-hidden="true"><FileIcon /></span>
                  <p>{emptyText}</p>
                  {documents.length === 0 && tab !== "image" && (
                    <button
                      type="button"
                      className="lib-upload"
                      disabled={uploading}
                      onClick={() => pickerRef.current?.click()}
                    >
                      <UploadIcon /> {allDocuments.length === 0 ? "Upload your first document" : "Upload a document"}
                    </button>
                  )}
                  <span className="doc-hint">Pictures, PDF, DOCX, TXT and Markdown files</span>
                </div>
              )}

              {shown.length > 0 && (
                <ul className="lib-grid">
                  {shown.map((item) => {
                    const kind = fileKind(item.filename);
                    const isPdf = kind === "pdf";

                    return (
                      <li className="lib-card" key={item.id}>
                        <div className="lib-card-top">
                          <span className={"lib-tile is-" + kind}>
                            {kind.toUpperCase()}
                          </span>
                          <div className="lib-card-text">
                            <span className="lib-name" title={item.filename}>{item.filename}</span>
                            <span className="lib-meta">
                              <span>
                                {new Date(item.createdAt).toLocaleDateString(undefined, {
                                  day: "numeric", month: "short", year: "numeric",
                                })}
                              </span>
                              <span className="lib-size">{item.sizeBytes ? sizeText(item.sizeBytes) : "—"}</span>
                            </span>
                            {(item.status !== "ready" || item.scanned) && (
                              <div className="lib-badges">
                                {item.status !== "ready" && (
                                  <span className={"doc-badge is-" + item.status}>{STATUS_LABELS[item.status]}</span>
                                )}
                                {item.scanned && <span className="doc-badge">Scanned</span>}
                              </div>
                            )}
                            {isBusy(item.status) && <ProcessingBar item={item} />}
                            {item.status === "failed" && (
                              <span className="doc-failure">{describeDocumentError(item.error)}</span>
                            )}
                            {item.status === "ready" && !!item.skippedPages && (
                              <span className="doc-hint">
                                {item.skippedPages === 1
                                  ? "1 scanned page was not read"
                                  : item.skippedPages + " scanned pages were not read"}
                              </span>
                            )}
                          </div>
                        </div>

                        <div className="lib-card-foot">
                          {item.status === "ready" && (
                            <Link className="lib-open" aria-label={"Make flashcards from " + item.filename} to={makeCardsLink(item.id)}>
                              Make flashcards
                            </Link>
                          )}
                          {item.hasOriginal && (
                            <button
                              type="button"
                              className="lib-open"
                              aria-label={"Open " + item.filename}
                              onClick={() => void openOriginal(item)}
                            >
                              {isPdf ? "Open" : "Download"}
                            </button>
                          )}
                          <MoveToSpace
                            kind="document"
                            id={item.id}
                            name={item.filename}
                            spaceId={item.spaceId}
                            disabled={item.status === "deleting"}
                            onMoved={(spaceId) => setSpace(item.id, spaceId)}
                            onError={setOpenError}
                          />
                          <button
                            type="button"
                            className="doc-delete"
                            aria-label={"Delete " + item.filename}
                            title="Delete document"
                            disabled={item.status === "deleting"}
                            onClick={() => {
                              void ask({ title: `Delete "${item.filename}"?`, text: "This cannot be undone.", action: "Delete", danger: true }).then((yes) => {
                                if (yes) void remove(item.id);
                              });
                            }}
                          >
                            <TrashIcon />
                          </button>
                        </div>
                      </li>
                    );
                  })}
                </ul>
              )}
            </section>

            <aside className="lib-side">
              <section className="lib-side-card lib-storage">
                <div className="lib-storage-text">
                  <h2>Storage</h2>
                  <span><strong>{usedText}</strong> {"of " + MAX_TOTAL_MB + " MB used"}</span>
                </div>
                <div
                  className="lib-meter"
                  role="progressbar"
                  aria-label="Space used"
                  aria-valuemin={0}
                  aria-valuemax={100}
                  aria-valuenow={usedPercent}
                  aria-valuetext={usedText + " of " + MAX_TOTAL_MB + " MB used"}
                >
                  <span className={usedPercent >= 90 ? "is-full" : ""} style={{ width: barPercent + "%" }} />
                </div>
              </section>

              <section className="lib-side-card lib-guide">
                <h2>Use a document in chat</h2>
                <p>Files in your library can give your conversations context.</p>
                <ol>
                  <li>Upload a document to your library.</li>
                  <li>Select it from Documents in chat.</li>
                  <li>Ask a question about its contents.</li>
                </ol>
              </section>
            </aside>
          </div>
        </div>
      </main>
    </WorkspaceShell>
  );
}
