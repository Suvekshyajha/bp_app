import { useEffect, useRef, useState } from "react";
import { ChatInput } from "../components/ChatInput";
import { ContextPanel } from "../components/ContextPanel";
import { ErrorBanner } from "../components/ErrorBanner";
import { SafeMarkdown } from "../components/SafeMarkdown";
import { TypingIndicator } from "../components/TypingIndicator";
import { WorkspaceShell } from "../components/WorkspaceShell";
import { RateLimitError, useChatSocket } from "../hooks/useChatSocket";
import { useChosenDocuments } from "../hooks/useChosenDocuments";
import { useDocuments } from "../hooks/useDocuments";
import { ask } from "../services/confirm";
import { MAX_SELECTED_DOCUMENTS } from "../services/documentLimits";
import type { RetrievedMessage } from "../types";

interface Exchange {
  id: string;
  question: string;
  answer: string;
  documentIds: readonly string[];
  sources: RetrievedMessage[];
  error?: string;
}

// A chat that is saved nowhere: it lives in this page's memory and, for the follow-up questions, in the server's.
// Leaving the page closes the connection, and the server then forgets it. It has its own small list instead of the
// ordinary chat's, whose buttons (remember, flashcard, edit) all save something.
export function TemporaryChatPage({ onLogout, displayName = "" }: { onLogout: () => void; displayName?: string }) {
  const [chatId] = useState(() => crypto.randomUUID());
  const [draft, setDraft] = useState("");
  const [exchanges, setExchanges] = useState<Exchange[]>([]);
  const [sending, setSending] = useState(false);
  const busy = useRef(false);
  const end = useRef<HTMLDivElement>(null);
  const { status, send, cancel } = useChatSocket(onLogout);
  const { documents, status: documentStatus } = useDocuments(onLogout);
  const { selectedDocIds, toggleDocument } = useChosenDocuments(documents, null);
  const ready = documents.filter((document) => document.status === "ready");
  const newest = exchanges[exchanges.length - 1];

  useEffect(() => {
    end.current?.scrollIntoView?.({ block: "end" });
  }, [exchanges.length, newest?.answer]);

  const change = (id: string, next: (one: Exchange) => Partial<Exchange>) =>
    setExchanges((all) => all.map((one) => (one.id === id ? { ...one, ...next(one) } : one)));

  const answer = async ({ id, question, documentIds }: Pick<Exchange, "id" | "question" | "documentIds">) => {
    if (busy.current) return;
    busy.current = true;
    setSending(true);
    change(id, () => ({ error: undefined, answer: "" }));

    try {
      const reply = await send(
        { query: question, conversation_id: chatId, user_message_id: id, temporary: true, ...(documentIds.length > 0 && { document_ids: [...documentIds] }) },
        (token) => change(id, (one) => ({ answer: one.answer + token })),
      );
      change(id, () => ({ answer: reply.answer, sources: reply.results }));
    } catch (failure) {
      const wait = failure instanceof RateLimitError ? ` You can try again in ${failure.retryAfter} seconds.` : "";
      change(id, () => ({ answer: "", error: (failure instanceof Error ? failure.message : "Something went wrong.") + wait }));
    } finally {
      busy.current = false;
      setSending(false);
    }
  };

  const submit = () => {
    const question = draft.trim();
    if (!question || busy.current) return;
    const one = { id: crypto.randomUUID(), question, answer: "", documentIds: selectedDocIds, sources: [] };
    setExchanges((all) => [...all, one]);
    setDraft("");
    void answer(one);
  };

  const mayLeave = () => exchanges.length === 0 || ask({
    title: "Leave the temporary chat?",
    text: "It is not saved anywhere, so you cannot open it again.",
    action: "Leave",
  });

  return (
    <WorkspaceShell current="temporary" title="Temporary chat" displayName={displayName} onLogout={onLogout} canLeave={mayLeave}>
      {status === "offline" && <ErrorBanner>Chat is offline. Reconnecting automatically…</ErrorBanner>}
      <main className="library-page temporary-page">
        <div className="temporary-column">
          <header>
            <h1>Temporary chat</h1>
            <p>Nothing here is saved, and nothing you saved before is used, except documents you tick.</p>
            <ul>
              <li>It is gone when you leave this page. If the connection was lost, the server forgets it an hour after your last message.</li>
              <li>To write a reply, your messages and parts of ticked documents are still sent to outside AI services (such as Groq and Google).</li>
              <li>AI can make mistakes. Nobody monitors chats for emergencies.</li>
            </ul>
          </header>

          <div className="temporary-messages" aria-live="polite" aria-relevant="additions text">
            {exchanges.map((one) => (
              <article key={one.id}>
                <h2 className="sr-only">You asked</h2>
                <p className="temporary-question">{one.question}</p>
                {one.answer && <><h2 className="sr-only">Answer</h2><SafeMarkdown text={one.answer} /></>}
                {one.error && (
                  <div className="temporary-error" role="alert">
                    <span>{one.error}</span>
                    {one.id === newest?.id && <button type="button" className="study-button" disabled={sending} onClick={() => void answer(one)}>Try again</button>}
                  </div>
                )}
                <ContextPanel items={one.sources} />
              </article>
            ))}
            {sending && !newest?.answer && <TypingIndicator />}
            <div ref={end} />
          </div>
        </div>
      </main>
      <footer className="composer-area">
        <div className="composer-wrap">
          <ChatInput
            value={draft} onChange={setDraft} onSend={submit} onStop={() => cancel(chatId)} sending={sending}
            placeholder="Ask a question…"
            header={
              <details className="temporary-documents">
                <summary>{selectedDocIds.length > 0 ? `Documents: ${selectedDocIds.length} ticked` : "Ask about documents"}</summary>
                {documentStatus === "loading" && <p>Loading…</p>}
                {documentStatus === "error" && <p role="alert">Your documents could not be loaded.</p>}
                {documentStatus === "ready" && ready.length === 0 && <p>No documents yet. You can add them in the Library, where they are saved.</p>}
                {ready.map((document) => (
                  <label key={document.id}>
                    <input
                      type="checkbox" checked={selectedDocIds.includes(document.id)} onChange={() => toggleDocument(document.id)}
                      disabled={!selectedDocIds.includes(document.id) && selectedDocIds.length >= MAX_SELECTED_DOCUMENTS}
                    />
                    <span>{document.filename}</span>
                  </label>
                ))}
              </details>
            }
          />
        </div>
      </footer>
    </WorkspaceShell>
  );
}
