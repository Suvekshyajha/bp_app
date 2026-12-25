import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import type { BudgetCardData, BudgetTickResult, ChatMessage } from "../types";
import type { HistoryStatus } from "../hooks/useChatMessages";
import { newestCardMessages } from "./budgetCards";
import { MessageBubble } from "./MessageBubble";
import { TypingIndicator } from "./TypingIndicator";
import { greetingFor } from "../services/personal";
import { LogoIcon } from "./Icons";

const prompts = [
  "Help me turn a rough idea into a simple plan.",
  "What patterns do you notice in my past conversations?",
  "Help me write a clear follow-up message.",
];

// The lists whose live card is on this message (none for most messages)
function liveListsOf(message: ChatMessage, newest: Map<string, string>): ReadonlySet<string> | undefined {
  if (!message.cards?.length) return undefined;

  return new Set(message.cards.filter((card) => newest.get(card.list_id) === message.id).map((card) => card.list_id));
}

export function MessageList({
  displayName = "",
  messages,
  isSending,
  historyStatus,
  hasEarlier,
  loadingEarlier,
  onLoadEarlier,
  onReload,
  onRetry,
  onEdit,
  onRegenerate,
  onSearchWeb,
  onForget,
  onProposalResolved,
  onAuthError,
  onBudgetTick,
  actionsDisabled,
  onPrompt,
}: {
  displayName?: string; // greeted by name in an empty chat
  messages: ChatMessage[];
  isSending: boolean;
  historyStatus: HistoryStatus;
  hasEarlier: boolean;
  loadingEarlier: boolean;
  onLoadEarlier: () => void;
  onReload: () => void;
  onRetry: (id: string) => void;
  onEdit: (id: string, text: string) => boolean;
  onRegenerate: (id: string) => void;
  onSearchWeb?: (id: string) => void;
  onForget?: (id: string, forgotten: boolean) => void;
  onProposalResolved?: (id: string, remembered: string[], journaled: number, recorded: number, listId?: string, cards?: BudgetCardData[]) => void;
  onAuthError?: () => void;
  onBudgetTick?: (recordId: string, done: boolean, amount?: string) => Promise<BudgetTickResult>;
  actionsDisabled: boolean;
  onPrompt: (prompt: string) => void;
}) {
  // Which message holds the live (newest) budget card of each list
  const newestCards = useMemo(() => newestCardMessages(messages), [messages]);
  const scrollRef = useRef<HTMLDivElement>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const shouldStickRef = useRef(true);
  const [hasScrolledUp, setHasScrolledUp] = useState(false);

  // Used to keep the view still when older messages are added above it
  const firstIdRef = useRef<string | undefined>(messages[0]?.id);
  const heightBeforeLoadRef = useRef(0);

  // Also follow the text while the last message grows during streaming
  const lastMessage = messages[messages.length - 1];
  const lastContent = lastMessage?.content;

  // Show "Thinking" only until the first token arrives
  const showTyping = isSending && lastMessage?.role !== "assistant";

  useEffect(() => {
    if (shouldStickRef.current) endRef.current?.scrollIntoView({ behavior: "auto", block: "end" });
  }, [messages.length, lastContent, isSending, historyStatus]);

  // Older messages were put at the top: push the scroll position down by the
  // height that was added, so the reader stays on the same message.
  useLayoutEffect(() => {
    const element = scrollRef.current;
    const firstId = messages[0]?.id;

    if (
      element &&
      heightBeforeLoadRef.current > 0 &&
      firstIdRef.current &&
      firstId !== firstIdRef.current
    ) {
      element.scrollTo({
        top: element.scrollTop + (element.scrollHeight - heightBeforeLoadRef.current),
        behavior: "instant",
      });
      heightBeforeLoadRef.current = 0;
    }

    firstIdRef.current = firstId;
  }, [messages]);

  const handleLoadEarlier = () => {
    heightBeforeLoadRef.current = scrollRef.current?.scrollHeight ?? 0;
    onLoadEarlier();
  };

  const handleScroll = () => {
    const element = scrollRef.current;
    if (!element) return;
    const nearBottom = element.scrollHeight - element.scrollTop - element.clientHeight < 90;
    shouldStickRef.current = nearBottom;
    setHasScrolledUp(!nearBottom && element.scrollHeight > element.clientHeight);
  };

  return (
    <>
    <div className="message-list-scroll" ref={scrollRef} onScroll={handleScroll}>
      <div className="message-list" aria-live="polite" aria-relevant="additions text">
        {hasEarlier && (
          <button type="button" className="load-earlier-button" onClick={handleLoadEarlier} disabled={loadingEarlier}>
            {loadingEarlier ? "Loading…" : "Load earlier messages"}
          </button>
        )}
        {historyStatus === "loading" && messages.length === 0 ? (
          <p className="history-notice">Loading messages…</p>
        ) : historyStatus === "error" && messages.length === 0 ? (
          <p className="history-notice">
            Could not load this chat. <button type="button" className="load-more-button" onClick={onReload}>Retry</button>
          </p>
        ) : messages.length === 0 ? (
          <section className="empty-state" aria-labelledby="welcome-title">
            <div className="empty-mark" aria-hidden="true"><LogoIcon /></div>
            <p className="eyebrow">{displayName ? "A CLEARER PLACE TO THINK" : "INFOMATE"}</p>
            <h1 id="welcome-title">{displayName ? greetingFor(displayName, new Date()) : "A clearer place to think."}</h1>
            <p className="empty-copy">Ask a question. When it helps, related messages from your past conversations can add context.</p>
            <div className="prompt-list" aria-label="Example prompts">
              {prompts.map((prompt) => (
                <button type="button" className="prompt-chip" key={prompt} onClick={() => onPrompt(prompt)}>{prompt}<span aria-hidden="true">↗</span></button>
              ))}
            </div>
          </section>
        ) : (
          messages.map((message, index) => (
            <MessageBubble
              key={message.id}
              message={message}
              question={messages[index - 1]?.role === "user" ? messages[index - 1].content : undefined}
              onRetry={onRetry}
              onEdit={onEdit}
              onRegenerate={onRegenerate}
              // Only the newest answer: searching again removes what follows it
              onSearchWeb={index === messages.length - 1 ? onSearchWeb : undefined}
              onForget={onForget}
              onProposalResolved={onProposalResolved}
              onAuthError={onAuthError}
              liveLists={liveListsOf(message, newestCards)}
              onBudgetTick={onBudgetTick}
              actionsDisabled={actionsDisabled}
              canRegenerate={message.role === "assistant" && messages[index - 1]?.role === "user"}
              isLast={index === messages.length - 1}
            />
          ))
        )}
        {showTyping && <TypingIndicator />}
        <div ref={endRef} />
      </div>
    </div>
      {hasScrolledUp && messages.length > 2 && (
        <button
          type="button"
          className="jump-latest"
          onClick={() => { shouldStickRef.current = true; endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" }); }}
        >Jump to latest ↓</button>
      )}
    </>
  );
}