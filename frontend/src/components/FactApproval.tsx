import { useState } from "react";
import type { FactProposal } from "../types";
import { UnauthorizedError, resolveFactProposal } from "../api";

const MAX_FACT_CHARS = 300;

interface Choice {
  approve: boolean;
  text: string;
}

// Facts the AI would like to remember from one question. Nothing is saved
// until the user picks what to keep (and may reword it first).
export function FactApproval({
  proposal,
  onResolved,
  onAuthError,
}: {
  proposal: FactProposal;
  onResolved: (remembered: string[]) => void;
  onAuthError?: () => void;
}) {
  const [choices, setChoices] = useState<Choice[]>(() =>
    proposal.items.map((item) => ({ approve: true, text: item.text })),
  );
  const [editing, setEditing] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const change = (position: number, update: Partial<Choice>) =>
    setChoices((current) =>
      current.map((choice, index) => (index === position ? { ...choice, ...update } : choice)),
    );

  const finish = (approveAny: boolean) => {
    setBusy(true);
    setError("");

    const decisions = proposal.items.map((item, position) => {
      const choice = choices[position];
      const text = choice.text.trim();
      return {
        index: item.index,
        approve: approveAny && choice.approve && text.length > 0,
        ...(text && text !== item.text ? { text } : {}),
      };
    });

    resolveFactProposal(proposal.thread_id, decisions)
      .then((remembered) => onResolved(remembered))
      .catch((problem: unknown) => {
        if (problem instanceof UnauthorizedError) onAuthError?.();
        else setError("Could not save your choice. Please try again.");
        setBusy(false);
      });
  };

  const chosen = choices.filter((choice) => choice.approve && choice.text.trim()).length;

  return (
    <section className="fact-approval" aria-label="Facts to remember">
      <p className="fact-approval-title">Remember this about you?</p>

      <ul className="fact-approval-list">
        {proposal.items.map((item, position) => {
          const choice = choices[position];

          return (
            <li key={item.index} className={choice.approve ? "" : "is-rejected"}>
              <label className="fact-approval-check">
                <input name="approve-fact"
                  type="checkbox"
                  checked={choice.approve}
                  disabled={busy}
                  onChange={(event) => change(position, { approve: event.target.checked })}
                />
                <span className="sr-only">Keep this fact</span>
              </label>

              <div className="fact-approval-body">
                {editing === position ? (
                  <input name="fact-text"
                    className="fact-approval-input"
                    type="text"
                    value={choice.text}
                    maxLength={MAX_FACT_CHARS}
                    aria-label="Edit fact"
                    autoFocus
                    onChange={(event) => change(position, { text: event.target.value })}
                    onBlur={() => setEditing(null)}
                    onKeyDown={(event) => {
                      if (event.key === "Enter" || event.key === "Escape") {
                        event.preventDefault();
                        event.stopPropagation();
                        setEditing(null);
                      }
                    }}
                  />
                ) : (
                  <span className="fact-approval-text">{choice.text}</span>
                )}
                {item.previous && (
                  <span className="fact-approval-previous">
                    {item.op === "replace" ? "Replaces" : "Updates"}: {item.previous}
                  </span>
                )}
              </div>

              {editing !== position && (
                <button
                  type="button"
                  className="fact-approval-edit"
                  disabled={busy}
                  onClick={() => setEditing(position)}
                >
                  Edit
                </button>
              )}
            </li>
          );
        })}
      </ul>

      {error && <p className="memory-error" role="alert">{error}</p>}

      <div className="fact-approval-actions">
        <button type="button" className="fact-approval-save" disabled={busy || chosen === 0} onClick={() => finish(true)}>
          {chosen === proposal.items.length ? "Remember" : `Remember ${chosen}`}
        </button>
        <button type="button" disabled={busy} onClick={() => finish(false)}>
          Don't remember
        </button>
      </div>
    </section>
  );
}
