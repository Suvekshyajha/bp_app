import { useState } from "react";
import type { FactProposal, ProposedFact } from "../types";
import { UnauthorizedError, resolveFactProposal } from "../api";
import { localDate, readableDate } from "../services/journalText";

const MAX_FACT_CHARS = 300;
const MAX_ENTRY_CHARS = 2000;
const MAX_TITLE_CHARS = 200;

interface Choice {
  approve: boolean;
  text: string;
  title: string;
  date: string;
}

const isJournal = (item: ProposedFact) => item.kind === "journal";

// What one question suggests keeping, in two separate groups: facts about
// the user (lasting truths) and journal entries (things that happened on a
// day). Nothing is saved until the user picks what to keep, and may change
// it first.
export function FactApproval({
  proposal,
  onResolved,
  onAuthError,
}: {
  proposal: FactProposal;
  onResolved: (remembered: string[], journaled: number) => void;
  onAuthError?: () => void;
}) {
  const [choices, setChoices] = useState<Choice[]>(() =>
    proposal.items.map((item) => ({
      approve: true, text: item.text, title: item.title ?? "", date: item.date ?? "",
    })),
  );
  const [editing, setEditing] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [today] = useState(() => localDate(new Date()));

  const change = (position: number, update: Partial<Choice>) =>
    setChoices((current) =>
      current.map((choice, index) => (index === position ? { ...choice, ...update } : choice)),
    );

  const keepable = (item: ProposedFact, choice: Choice) =>
    choice.approve && choice.text.trim().length > 0 && (!isJournal(item) || /^\d{4}-\d{2}-\d{2}$/.test(choice.date));

  const finish = (approveAny: boolean) => {
    setBusy(true);
    setError("");

    const decisions = proposal.items.map((item, position) => {
      const choice = choices[position];
      const approve = approveAny && keepable(item, choice);
      const text = choice.text.trim();
      const title = choice.title.trim();

      if (!approve) return { index: item.index, approve };

      return {
        index: item.index,
        approve,
        ...(isJournal(item) && title !== (item.title ?? "") ? { title } : {}),
        ...(text !== item.text ? { text } : {}),
        ...(isJournal(item) && choice.date !== item.date ? { date: choice.date } : {}),
      };
    });

    resolveFactProposal(proposal.thread_id, decisions)
      .then((result) => onResolved(result.remembered, result.journaled))
      .catch((problem: unknown) => {
        if (problem instanceof UnauthorizedError) onAuthError?.();
        else setError("Could not save your choice. Please try again.");
        setBusy(false);
      });
  };

  const positions = proposal.items.map((item, position) => ({ item, position }));
  const entries = positions.filter(({ item }) => isJournal(item));
  const facts = positions.filter(({ item }) => !isJournal(item));
  const chosen = positions.filter(({ item, position }) => keepable(item, choices[position])).length;
  const all = chosen === proposal.items.length;

  let saveLabel: string;
  if (entries.length === 0) saveLabel = all ? "Remember" : `Remember ${chosen}`;
  else if (facts.length === 0) saveLabel = all ? "Save to journal" : `Save ${chosen} to journal`;
  else saveLabel = all ? "Save" : `Save ${chosen}`;

  return (
    <section className="fact-approval" aria-label={facts.length ? "Facts to remember" : "Journal entries to save"}>
      {entries.length > 0 && (
        <div role="group" aria-labelledby={proposal.thread_id + "-journal"} className="fact-approval-group">
          <p className="fact-approval-title" id={proposal.thread_id + "-journal"}>Save to your journal?</p>
          <ul className="fact-approval-list">
            {entries.map(({ item, position }) => {
              const choice = choices[position];

              return (
                <li key={item.index} className={"journal-proposal " + (choice.approve ? "" : "is-rejected")}>
                  <label className="fact-approval-check">
                    <input name="approve-entry"
                      type="checkbox"
                      checked={choice.approve}
                      disabled={busy}
                      onChange={(event) => change(position, { approve: event.target.checked })}
                    />
                    <span className="sr-only">Save this entry</span>
                  </label>
                  <div className="fact-approval-body">
                    <input name="entry-title"
                      className="fact-approval-input journal-proposal-title"
                      type="text"
                      value={choice.title}
                      maxLength={MAX_TITLE_CHARS}
                      aria-label="Entry title"
                      disabled={busy || !choice.approve}
                      onChange={(event) => change(position, { title: event.target.value })}
                    />
                    <textarea name="entry-text"
                      className="fact-approval-input journal-proposal-text"
                      value={choice.text}
                      maxLength={MAX_ENTRY_CHARS}
                      rows={2}
                      aria-label="Entry text"
                      disabled={busy || !choice.approve}
                      onChange={(event) => change(position, { text: event.target.value })}
                    />
                    <span className="journal-proposal-date">
                      <input name="entry-date"
                        type="date"
                        value={choice.date}
                        max={today}
                        aria-label="Entry date"
                        disabled={busy || !choice.approve}
                        onChange={(event) => change(position, { date: event.target.value })}
                      />
                      {choice.date && <span>{readableDate(choice.date)}</span>}
                    </span>
                    {item.date_unsure && choice.date === item.date && (
                      <span className="fact-approval-previous">No clear day in your message: please check the date.</span>
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
        </div>
      )}

      {facts.length > 0 && (
        <div role="group" aria-labelledby={proposal.thread_id + "-facts"} className="fact-approval-group">
          <p className="fact-approval-title" id={proposal.thread_id + "-facts"}>Remember this about you?</p>
          <ul className="fact-approval-list">
            {facts.map(({ item, position }) => {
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
        </div>
      )}

      {error && <p className="memory-error" role="alert">{error}</p>}

      <div className="fact-approval-actions">
        <button type="button" className="fact-approval-save" disabled={busy || chosen === 0} onClick={() => finish(true)}>
          {saveLabel}
        </button>
        <button type="button" disabled={busy} onClick={() => finish(false)}>
          {entries.length === 0 ? "Don't remember" : "Not now"}
        </button>
      </div>
    </section>
  );
}
