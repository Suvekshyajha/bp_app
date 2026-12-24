import { useRef, useState } from "react";
import type { StudySources } from "../../hooks/useStudySources";
import { ACCEPTED_EXTENSIONS, LIMITS_TEXT, MAX_SELECTED_DOCUMENTS } from "../../services/documentLimits";
import { describeProgress, isBusy } from "../documentStatus";
import { Link } from "react-router-dom";
import { FileIcon, UploadIcon } from "../Icons";
import { EmptyState, WaitingNote } from "./StudyNotes";

const kindOf = (filename: string) => (filename.split(".").pop() ?? "").toUpperCase().replace("JPEG", "JPG").slice(0, 4);

// The user's documents, with a tick for each one to study from. Files can be added here too.
export function SourcesPanel({ sources }: { sources: StudySources }) {
  const { documents, status, chosen, full, uploading, uploadProgress, uploadName, error } = sources;
  const picker = useRef<HTMLInputElement>(null);
  // Only a phone folds the list. Coming with documents already chosen, it starts folded there.
  const [open, setOpen] = useState(() => !new URLSearchParams(window.location.search).has("docs"));

  return (
    <section className={"study-panel study-sources" + (open ? "" : " is-folded")} aria-labelledby="study-sources-title">
      <div className="study-panel-head">
        <h2 id="study-sources-title">Sources</h2>
        <span className="study-muted">
          {chosen.length} of {MAX_SELECTED_DOCUMENTS} chosen
        </span>
        <button type="button" className="study-fold" aria-expanded={open} onClick={() => setOpen((value) => !value)}>
          {open ? "Hide" : "Change"}
        </button>
      </div>

      <div className="study-sources-body">
        <input
          ref={picker}
          className="sr-only"
          type="file"
          name="study-upload"
          aria-label="Upload a file to study"
          accept={ACCEPTED_EXTENSIONS.join(",")}
          tabIndex={-1}
          onChange={(event) => {
            const file = event.target.files?.[0];
            event.target.value = "";
            if (file) void sources.upload(file);
          }}
        />
        <button
          type="button"
          className="study-button study-button--wide"
          disabled={uploading}
          title={LIMITS_TEXT}
          onClick={() => picker.current?.click()}
        >
          <UploadIcon />
          {uploading ? "Uploading " + Math.round((uploadProgress ?? 0) * 100) + "%" : "Upload a document"}
        </button>
        {uploading && uploadName && <p className="study-muted study-clip">{uploadName}</p>}

        {error && (
          <p className="study-error" role="alert">
            {error}{" "}
            <button type="button" className="study-link" onClick={sources.dismissError}>
              Dismiss
            </button>
          </p>
        )}

        {status === "loading" && <p className="study-muted">Loading your documents…</p>}
        {status === "error" && (
          <p className="study-error" role="alert">
            Your documents could not be loaded.{" "}
            <button type="button" className="study-link" onClick={() => void sources.refresh()}>
              Try again
            </button>
          </p>
        )}
        {status === "ready" && documents.length === 0 && (
          <EmptyState icon={<FileIcon />} title="No documents yet">
            Upload a file from your computer (PDF, Word, text or a picture), or go to your{" "}
            <Link to="/library">Library</Link>.
          </EmptyState>
        )}

        <ul className="study-documents">
          {documents.map((item) => {
            const busy = isBusy(item.status);
            const failed = !busy && item.status.toLowerCase() === "failed";
            const ticked = chosen.includes(item.id);

            return (
              <li key={item.id}>
                <label className={ticked ? "is-ticked" : ""}>
                  <input
                    type="checkbox"
                    checked={ticked}
                    disabled={busy || failed || (full && !ticked)}
                    onChange={() => sources.toggle(item.id)}
                  />
                  <span className="study-doc">
                    <span className="study-file">{item.filename}</span>
                    <small className={"study-status is-" + (busy ? "busy" : failed ? "failed" : "ready")}>
                      <i className="study-kind" aria-hidden="true">{kindOf(item.filename)}</i>
                      <span className={busy ? "study-spinner" : "study-dot"} aria-hidden="true" />
                      {busy ? describeProgress(item.status, item.stage).label + "…" : failed ? "Could not be read" : "Ready"}
                    </small>
                  </span>
                </label>
              </li>
            );
          })}
        </ul>
        {documents.some((item) => isBusy(item.status)) && (
          <WaitingNote title="Processing your document…" />
        )}
        {documents.some((item) => !isBusy(item.status) && item.status.toLowerCase() === "failed") && (
          <p className="study-muted">A file that could not be read can be uploaded again, or deleted in your Library.</p>
        )}
        {full && <p className="study-muted">That is the most at once. Untick one to choose another.</p>}
      </div>
    </section>
  );
}
