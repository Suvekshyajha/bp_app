import type { JournalSummary } from "../types";
import type { ShownSummary } from "../hooks/useJournalSummary";
import { readableDate } from "../services/journalText";
import { SummaryText } from "./SummaryText";

// The summary beside the entries, with the entries that were read
export function JournalSummaryPanel({ summary, onClose, onOpen }: {
  summary: ShownSummary;
  onClose: () => void;
  onOpen: (entry: JournalSummary) => void;
}) {
  return (
    <section className="journal-summary" aria-label={"Summary: " + summary.label}>
      <div className="journal-summary-head">
        <strong>Summary · {summary.label}</strong>
        <button type="button" className="doc-link" onClick={onClose}>Close</button>
      </div>
      {summary.state === "loading" && (
        <p className="lib-loading" role="status"><span className="doc-spinner" aria-hidden="true" /> Writing the summary…</p>
      )}
      {summary.state === "error" && <p className="doc-error" role="alert"><span>{summary.problem}</span></p>}
      {summary.state === "done" && summary.result && !summary.result.text && (
        <p className="journal-empty">No entries to summarize.</p>
      )}
      {summary.state === "done" && summary.result?.text && (
        <>
          <SummaryText text={summary.result.text} />
          <ul className="journal-summary-used" aria-label="Entries read">
            {summary.result.used.map((entry, index) => (
              <li key={entry.id}>
                <span>J{index + 1} · {readableDate(entry.entryDate)} · </span>
                <button
                  type="button"
                  className="doc-link"
                  onClick={() => onOpen({ id: entry.id, title: entry.title, entryDate: entry.entryDate, preview: "" })}
                >
                  {entry.title || "Untitled"}
                </button>
              </li>
            ))}
          </ul>
          {summary.result.matched > summary.result.used.length && (
            <p className="doc-hint">
              Only the newest {summary.result.used.length} of {summary.result.matched} matching entries were read.
            </p>
          )}
        </>
      )}
    </section>
  );
}
