import { ask } from "../services/confirm";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import type { Fact, FactProposal } from "../types";
import { FactApproval } from "./FactApproval";
import {
  UnauthorizedError,
  createFact,
  deleteAllFacts,
  deleteFact,
  getFacts,
  updateFact,
} from "../api";

const MAX_FACT_CHARS = 300;

// Short facts the AI keeps about the user. Everything here can be changed or
// deleted: a fact the user cannot see or fix is what this tab prevents.
export function FactsTab({ onAuthError }: { onAuthError: () => void }) {
  const [facts, setFacts] = useState<Fact[]>([]);
  const [proposals, setProposals] = useState<FactProposal[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [newText, setNewText] = useState("");
  const [editingId, setEditingId] = useState("");
  const [editText, setEditText] = useState("");
  const onAuthErrorRef = useRef(onAuthError);

  useEffect(() => {
    onAuthErrorRef.current = onAuthError;
  }, [onAuthError]);

  const fail = useCallback((problem: unknown, fallback: string) => {
    if (problem instanceof UnauthorizedError) onAuthErrorRef.current();
    else setError(problem instanceof Error && !problem.message.startsWith("HTTP") ? problem.message : fallback);
  }, []);

  // Bumped to load the list again (after a proposal is decided)
  const [version, setVersion] = useState(0);

  useEffect(() => {
    let active = true;

    getFacts()
      .then((body) => {
        if (!active) return;
        setFacts(body.items);
        setProposals(body.proposals);
      })
      .catch((problem: unknown) => {
        if (active) fail(problem, "Could not load what the AI knows about you. Please try again.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [fail, version]);

  // Runs one change; the list is only updated when the server agreed
  const run = (action: () => Promise<void>, message: string) => {
    setBusy(true);
    setError("");
    action()
      .catch((problem: unknown) => fail(problem, message))
      .finally(() => setBusy(false));
  };

  const add = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const text = newText.trim();
    if (!text) return;

    run(async () => {
      const fact = await createFact(text);
      setFacts((current) => [fact, ...current]);
      setNewText("");
    }, "Could not add the fact. Please try again.");
  };

  const save = (fact: Fact) => {
    const text = editText.trim();
    if (!text || text === fact.content) {
      setEditingId("");
      return;
    }

    run(async () => {
      const changed = await updateFact(fact.id, text);
      setFacts((current) => [changed, ...current.filter((item) => item.id !== fact.id)]);
      setEditingId("");
    }, "Could not save the fact. Please try again.");
  };

  const remove = (fact: Fact) => {
    run(async () => {
      await deleteFact(fact.id);
      setFacts((current) => current.filter((item) => item.id !== fact.id));
    }, "Could not delete the fact. Please try again.");
  };

  const removeAll = async () => {
    if (!(await ask({ title: "Delete everything the AI knows about you?", text: "This cannot be undone.", action: "Delete all", danger: true }))) return;

    run(async () => {
      await deleteAllFacts();
      setFacts([]);
    }, "Could not delete the facts. Please try again.");
  };

  return (
    <>
      <p className="memory-intro">
        Short facts the AI has picked up about you and uses in every chat. Edit
        anything that is wrong. A fact you edit or add yourself stays even if
        you forget the messages it came from.
      </p>

      <form className="memory-search" onSubmit={add}>
        <input name="new-fact"
          type="text"
          value={newText}
          maxLength={MAX_FACT_CHARS}
          placeholder="Add a fact, for example: Prefers short answers"
          aria-label="New fact"
          onChange={(event) => setNewText(event.target.value)}
        />
        <button type="submit" disabled={busy || !newText.trim()}>Add</button>
      </form>

      {error && <p className="memory-error" role="alert">{error}</p>}

      {proposals.length > 0 && (
        <div className="fact-pending">
          <p className="memory-meta">Waiting for your approval</p>
          {proposals.map((proposal) => (
            <FactApproval
              key={proposal.thread_id}
              proposal={proposal}
              onAuthError={onAuthError}
              onResolved={() => {
                setProposals((current) => current.filter((p) => p.thread_id !== proposal.thread_id));
                setVersion((current) => current + 1);
              }}
            />
          ))}
        </div>
      )}

      <ul className="memory-list">
        {facts.map((fact) => (
          <li key={fact.id}>
            {editingId === fact.id ? (
              <form
                className="fact-edit"
                onSubmit={(event) => {
                  event.preventDefault();
                  save(fact);
                }}
              >
                <input name="edit-fact"
                  type="text"
                  value={editText}
                  maxLength={MAX_FACT_CHARS}
                  aria-label="Edit fact"
                  autoFocus
                  onChange={(event) => setEditText(event.target.value)}
                  onKeyDown={(event) => {
                    if (event.key === "Escape") {
                      event.stopPropagation();
                      setEditingId("");
                    }
                  }}
                />
                <div className="memory-actions">
                  <button type="submit" disabled={busy || !editText.trim()}>Save</button>
                  <button type="button" onClick={() => setEditingId("")}>Cancel</button>
                </div>
              </form>
            ) : (
              <>
                <p className="fact-content">{fact.content}</p>
                <span className="memory-meta">
                  {fact.user_edited ? "Written by you" : "Learned from a chat"}
                </span>
                <div className="memory-actions">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => {
                      setEditingId(fact.id);
                      setEditText(fact.content);
                    }}
                  >
                    Edit
                  </button>
                  <button type="button" disabled={busy} onClick={() => remove(fact)}>
                    Delete
                  </button>
                </div>
              </>
            )}
          </li>
        ))}
      </ul>

      {loading && <p className="memory-note">Loading…</p>}
      {!loading && !error && facts.length === 0 && (
        <p className="memory-note">The AI has not learned anything about you yet.</p>
      )}
      {facts.length > 0 && (
        <div className="memory-actions">
          <button type="button" disabled={busy} onClick={removeAll}>Delete all facts</button>
        </div>
      )}
    </>
  );
}
