import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { ask } from "../services/confirm";
import type { Memory } from "../types";
import {
  UnauthorizedError,
  getMemories,
  searchMemories,
  setMessageForgotten,
} from "../api";
import { useModal } from "../hooks/useModal";
import { CloseIcon } from "./Icons";
import { FactsTab } from "./FactsTab";

const SHOWN_CHARS = 220;

function short(text: string): string {
  return text.length > SHOWN_CHARS ? text.slice(0, SHOWN_CHARS) + "…" : text;
}

function day(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "" : date.toLocaleDateString();
}

// Everything the AI can remember, from all chats, with Forget and Remember.
export function MemoryPanel({
  onClose,
  onChanged,
  onAuthError,
}: {
  onClose: () => void;
  onChanged: (conversationId: string, messageId: string, forgotten: boolean) => void;
  onAuthError: () => void;
}) {
  const [tab, setTab] = useState<"facts" | "messages">("facts");
  const [items, setItems] = useState<Memory[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [searchedFor, setSearchedFor] = useState(""); // "" = the full list
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState("");
  const [error, setError] = useState("");
  // Only the newest request may fill the list
  const requestRef = useRef(0);
  const box = useModal();
  const onAuthErrorRef = useRef(onAuthError);

  useEffect(() => {
    onAuthErrorRef.current = onAuthError;
  }, [onAuthError]);

  const fail = useCallback((problem: unknown, message: string) => {
    if (problem instanceof UnauthorizedError) onAuthErrorRef.current();
    else setError(message);
  }, []);

  const fetchInto = useCallback(
    (search: string, from: string | null) => {
      const request = ++requestRef.current;

      (search ? searchMemories(search) : getMemories(from))
        .then((page) => {
          if (request !== requestRef.current) return;

          setItems((current) => (from ? [...current, ...page.items] : page.items));
          setCursor(page.next_cursor);
          setLoading(false);
        })
        .catch((problem: unknown) => {
          if (request !== requestRef.current) return;

          setLoading(false);
          fail(problem, "Could not load your memories. Please try again.");
        });
    },
    [fail],
  );

  useEffect(() => {
    fetchInto("", null);
  }, [fetchInto]);

  const show = (search: string) => {
    setSearchedFor(search);
    setError("");
    setItems([]);
    setCursor(null);
    setLoading(true);
    fetchInto(search, null);
  };

  const handleSearch = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    show(text.trim());
  };

  const toggle = async (memory: Memory) => {
    const forgotten = !memory.forgotten;

    if (
      forgotten &&
      !(await ask({
        title: "Forget this question and its reply?",
        text: "The AI will no longer use them in any chat. They stay visible in their chat, and you can undo this with Remember.",
        action: "Forget",
      }))
    ) {
      return;
    }

    setBusyId(memory.message_id);
    setError("");

    setMessageForgotten(memory.conversation_id, memory.message_id, forgotten)
      .then(() => {
        setItems((current) =>
          current.map((item) =>
            item.message_id === memory.message_id ? { ...item, forgotten } : item,
          ),
        );
        onChanged(memory.conversation_id, memory.message_id, forgotten);
      })
      .catch((problem: unknown) =>
        fail(problem, "Could not change what the AI remembers. Please try again."),
      )
      .finally(() => setBusyId(""));
  };

  return (
    <dialog
      ref={box}
      className="memory-window"
      aria-labelledby="memory-title"
      onCancel={(event) => {
        if (event.target !== event.currentTarget) return;
        event.preventDefault();
        onClose();
      }}
      onMouseDown={(event) => event.target === event.currentTarget && onClose()}
    >
      <div className="memory-panel">
        <header className="memory-header">
          <h2 id="memory-title">What the AI remembers</h2>
          <button type="button" className="memory-close" aria-label="Close memory" onClick={onClose}>
            <CloseIcon />
          </button>
        </header>

        <div className="memory-tabs" role="tablist" aria-label="Memory">
          <button type="button" role="tab" aria-selected={tab === "facts"} onClick={() => setTab("facts")}>
            Facts
          </button>
          <button type="button" role="tab" aria-selected={tab === "messages"} onClick={() => setTab("messages")}>
            Messages
          </button>
        </div>

        {tab === "facts" ? (
          <FactsTab onAuthError={onAuthError} />
        ) : (
        <>
        <p className="memory-intro">
          Your questions from all chats. If the same information appears in
          several places, use <strong>Find related</strong> and forget each one.
        </p>

        <form className="memory-search" onSubmit={handleSearch}>
          <input name="memory-search"
            type="search"
            value={text}
            maxLength={500}
            placeholder="Search by topic, for example: family"
            aria-label="Search your memories"
            onChange={(event) => setText(event.target.value)}
          />
          <button type="submit">Search</button>
          {searchedFor && (
            <button type="button" onClick={() => { setText(""); show(""); }}>Show all</button>
          )}
        </form>

        {error && <p className="memory-error" role="alert">{error}</p>}

        <ul className="memory-list">
          {items.map((memory) => (
            <li key={memory.message_id} className={memory.forgotten ? "is-forgotten" : ""}>
              <span className="memory-meta">
                {memory.conversation_title || "Chat"} · {day(memory.created_at)}
                {memory.forgotten && " · Forgotten"}
              </span>
              <p className="memory-question">{short(memory.question)}</p>
              {memory.answer && <p className="memory-answer">{short(memory.answer)}</p>}
              <div className="memory-actions">
                <button type="button" disabled={busyId !== ""} onClick={() => void toggle(memory)}>
                  {memory.forgotten ? "Remember" : "Forget"}
                </button>
                <button
                  type="button"
                  disabled={loading}
                  onClick={() => {
                    const search = memory.question.slice(0, 500);
                    setText(search);
                    show(search);
                  }}
                >
                  Find related
                </button>
              </div>
            </li>
          ))}
        </ul>

        {loading && <p className="memory-note">Loading…</p>}
        {!loading && !error && items.length === 0 && (
          <p className="memory-note">
            {searchedFor ? "Nothing related was found." : "Nothing is remembered yet."}
          </p>
        )}
        {cursor && !loading && (
          <button
            type="button"
            className="load-more-button"
            onClick={() => { setLoading(true); fetchInto("", cursor); }}
          >
            Load more
          </button>
        )}
        </>
        )}
      </div>
    </dialog>
  );
}
