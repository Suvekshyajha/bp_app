import { useRef } from "react";
import type { WebChoice } from "./webMode";
import type { DocumentInfo } from "../types";
import { ACCEPTED_EXTENSIONS } from "../services/documentLimits";
import { STATUS_LABELS, isBusy } from "./documentStatus";
import { CloseIcon, FileIcon, PaperclipIcon } from "./Icons";
import { WebSearchSwitch } from "./WebSearchSwitch";

// Above the message box: files being uploaded or read, and the ones chosen for the next question
export function AttachmentBar({ documents, listedDocuments, selectedDocIds, uploading, uploadProgress, documentError, docsOpen, toggleDocument, dismissDocumentError }: {
  documents: DocumentInfo[];
  listedDocuments: DocumentInfo[];
  selectedDocIds: readonly string[];
  uploading: boolean;
  uploadProgress: number | null | undefined;
  documentError: string | null;
  docsOpen: boolean;
  toggleDocument: (id: string) => void;
  dismissDocumentError: () => void;
}) {
  const attachedDocs = selectedDocIds.flatMap((id) => {
    const found = documents.find((item) => item.id === id);
    return found ? [found] : [];
  });

  const busyDocs = listedDocuments.filter((item) => isBusy(item.status));
  const showDocError = Boolean(documentError) && !docsOpen;

  return attachedDocs.length > 0 ||
    busyDocs.length > 0 ||
    uploading ||
    showDocError ? (
      <div className="doc-chips" aria-label="Attached documents">
        {uploading && (
          <span className="doc-chip is-busy">
            <span className="doc-spinner" aria-hidden="true" />
            <span className="doc-chip-name">
              {uploadProgress != null && uploadProgress > 0 && uploadProgress < 1
                ? "Uploading " + Math.round(uploadProgress * 100) + "%"
                : "Uploading…"}
            </span>
          </span>
        )}

        {busyDocs.map((item) => (
          <span className="doc-chip is-busy" key={item.id} title={item.filename}>
            <span className="doc-spinner" aria-hidden="true" />
            <span className="doc-chip-name">{item.filename}</span>
            <span className="doc-chip-state">{STATUS_LABELS[item.status]}</span>
          </span>
        ))}

        {attachedDocs.map((item) => (
          <span className="doc-chip" key={item.id} title={item.filename}>
            <FileIcon />
            <span className="doc-chip-name">{item.filename}</span>
            <button
              type="button"
              aria-label={"Stop asking about " + item.filename}
              onClick={() => toggleDocument(item.id)}
            >
              <CloseIcon />
            </button>
          </span>
        ))}

        {showDocError && (
          <span className="doc-chip is-error" role="alert">
            <span className="doc-chip-name">{documentError}</span>
            <button
              type="button"
              aria-label="Dismiss"
              onClick={dismissDocumentError}
            >
              <CloseIcon />
            </button>
          </span>
        )}
      </div>
    ) : null;
}

// Under the message box: attach a file, choose documents, search the web
export function ComposerTools({ uploading, attachFiles, docsOpen, setDocsOpen, chosen, webMode, setWebMode }: {
  uploading: boolean;
  attachFiles: (files: FileList | null) => void;
  docsOpen: boolean;
  setDocsOpen: (change: (open: boolean) => boolean) => void;
  chosen: number;
  webMode: WebChoice;
  setWebMode: (mode: WebChoice) => void;
}) {
  const attachInputRef = useRef<HTMLInputElement>(null);

  return (
    <>
      <input
        ref={attachInputRef}
        id="composer-file-input"
        className="sr-only"
        type="file"
        aria-label="Attach a file"
        accept={ACCEPTED_EXTENSIONS.join(",")}
        tabIndex={-1}
        onChange={(event) => {
          const files = event.target.files;
          attachFiles(files);
          event.target.value = "";
        }}
      />

      <button
        type="button"
        className="composer-tool"
        disabled={uploading}
        aria-label="Attach a document"
        title="Attach a document or picture (PDF, DOCX, TXT, MD, PNG, JPG, WEBP)"
        onClick={() => attachInputRef.current?.click()}
      >
        <PaperclipIcon />
      </button>

      <button
        type="button"
        className={"composer-tool composer-tool--text" + (docsOpen ? " is-active" : "")}
        aria-expanded={docsOpen}
        onClick={() => setDocsOpen((open) => !open)}
      >
        Documents
        {chosen > 0 && (
          <span className="composer-badge">{chosen}</span>
        )}
      </button>

      <WebSearchSwitch value={webMode} onChange={setWebMode} />
    </>
  );
}
