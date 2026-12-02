import { useRef, useState } from "react";
import { Link } from "react-router-dom";
import { UnauthorizedError, fetchOriginal } from "../api";
import type { DocumentInfo } from "../types";
import { useDocuments } from "../hooks/useDocuments";
import { LIBRARY_TABS, filterDocuments, type LibraryTab } from "../components/libraryFilter";
import { STATUS_LABELS, describeDocumentError } from "../components/documentStatus";
import { ACCEPTED_EXTENSIONS, MAX_TOTAL_MB } from "../services/documentLimits";
import { FileIcon, TrashIcon, UploadIcon } from "../components/Icons";
import { ThemeToggle } from "../components/ThemeToggle";

// How long a downloaded file stays readable for the tab or the download
const KEEP_URL_MS = 60_000;

function sizeText(bytes: number): string {
  if (bytes < 1024 * 1024) return Math.max(1, Math.round(bytes / 1024)) + " KB";
  return (bytes / 1024 / 1024).toFixed(1) + " MB";
}

export function LibraryPage({ onLogout }: { onLogout: () => void }) {
  const { documents, status, uploading, error, upload, remove, refresh, dismissError } =
    useDocuments(onLogout);
  const [tab, setTab] = useState<LibraryTab>("recent");
  const [query, setQuery] = useState("");
  const [openError, setOpenError] = useState<string | null>(null);
  const pickerRef = useRef<HTMLInputElement>(null);

  const shown = filterDocuments(documents, tab, query);
  const usedMb = documents.reduce((sum, d) => sum + (d.sizeBytes ?? 0), 0) / 1024 / 1024;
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
      ? "Image upload is not supported yet."
      : query.trim()
        ? "No documents match your search."
        : "No documents here yet.";

  return (
    <main className="library-page">
      <div className="library-inner">
        <header className="library-head">
          <Link to="/chat" className="library-back">Back to chat</Link>
          <ThemeToggle />
        </header>

        <div className="library-title">
          <h1>Library</h1>
          <span className="doc-hint">{usedMb.toFixed(1) + " of " + MAX_TOTAL_MB + " MB used"}</span>
        </div>

        <div className="library-toolbar">
          <input
            type="search"
            className="library-search"
            aria-label="Search your documents by name"
            placeholder="Search by file name"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
          />
          <input
            ref={pickerRef}
            className="sr-only"
            type="file"
            aria-label="Upload a file"
            accept={ACCEPTED_EXTENSIONS.join(",")}
            tabIndex={-1}
            onChange={(event) => {
              const file = event.target.files?.[0];
              event.target.value = "";
              if (file) void upload(file);
            }}
          />
          <button
            type="button"
            className="doc-upload-button"
            disabled={uploading}
            onClick={() => pickerRef.current?.click()}
          >
            <UploadIcon />
            {uploading ? "Uploading…" : "Upload"}
          </button>
        </div>

        <div className="library-tabs" role="tablist" aria-label="Kinds of documents">
          {LIBRARY_TABS.map((item) => (
            <button
              key={item.id}
              type="button"
              role="tab"
              aria-selected={tab === item.id}
              className={"library-tab" + (tab === item.id ? " is-active" : "")}
              onClick={() => setTab(item.id)}
            >
              {item.label}
            </button>
          ))}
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

        {status === "loading" && <p className="doc-hint">Loading…</p>}

        {status === "error" && (
          <p className="doc-error" role="alert">
            <span>Could not load your documents.</span>
            <button type="button" className="doc-link" onClick={() => void refresh()}>Try again</button>
          </p>
        )}

        {status === "ready" && shown.length === 0 && <p className="doc-empty">{emptyText}</p>}

        {shown.length > 0 && (
          <ul className="doc-list library-list">
            {shown.map((item) => (
              <li className="doc-item" key={item.id}>
                <span className="doc-file-icon" aria-hidden="true"><FileIcon /></span>
                <div className="doc-info">
                  <span className="doc-name" title={item.filename}>{item.filename}</span>
                  <span className={"doc-badge is-" + item.status}>{STATUS_LABELS[item.status]}</span>
                  <span className="doc-hint">
                    {new Date(item.createdAt).toLocaleDateString()}
                    {item.sizeBytes ? " · " + sizeText(item.sizeBytes) : ""}
                  </span>
                  {item.status === "failed" && (
                    <span className="doc-failure">{describeDocumentError(item.error)}</span>
                  )}
                </div>
                {item.hasOriginal && (
                  <button
                    type="button"
                    className="library-open"
                    aria-label={"Open " + item.filename}
                    onClick={() => void openOriginal(item)}
                  >
                    {item.filename.toLowerCase().endsWith(".pdf") ? "Open" : "Download"}
                  </button>
                )}
                <button
                  type="button"
                  className="doc-delete"
                  aria-label={"Delete " + item.filename}
                  title="Delete document"
                  disabled={item.status === "deleting"}
                  onClick={() => {
                    if (window.confirm(`Delete "${item.filename}"? This cannot be undone.`)) {
                      void remove(item.id);
                    }
                  }}
                >
                  <TrashIcon />
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </main>
  );
}
