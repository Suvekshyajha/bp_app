import { useState } from "react";
import { InfoIcon } from "./Icons";

// A chat this long no longer fits in the AI's memory: all messages, yours and
// the assistant's (20 exchanges)
export const CONTINUE_AT = 40;

// Chats whose banner was closed. In memory only: a reload shows it again.
const dismissedChats = new Set<string>();

export function ContinueBanner({
  conversationId,
  messageCount,
  continuedTo,
  onContinue,
  onOpen,
}: {
  conversationId: string;
  messageCount: number;
  continuedTo?: string | null;
  // Starts the new chat; rejects when it could not be made
  onContinue: () => Promise<void>;
  onOpen: (conversationId: string) => void;
}) {
  const [pending, setPending] = useState(false);
  const [failed, setFailed] = useState(false);
  const [, redraw] = useState(0);

  if (messageCount < CONTINUE_AT || dismissedChats.has(conversationId)) return null;

  const start = () => {
    if (pending) return;

    setPending(true);
    setFailed(false);

    onContinue()
      .catch(() => setFailed(true))
      .finally(() => setPending(false));
  };

  const dismiss = () => {
    dismissedChats.add(conversationId);
    redraw((n) => n + 1);
  };

  return (
    <div className="continue-banner">
      <span className="continue-banner-mark" aria-hidden="true"><InfoIcon /></span>

      <span className="continue-banner-text">
        <strong>This chat is getting long</strong>
        The assistant may forget its earliest messages. Continue in a new chat to carry on with a summary.
      </span>

      {continuedTo ? (
        <button type="button" className="continue-banner-go" onClick={() => onOpen(continuedTo)}>
          Open the continued chat
        </button>
      ) : (
        <button type="button" className="continue-banner-go" disabled={pending} onClick={start}>
          Continue in a new chat
        </button>
      )}

      <button type="button" className="continue-banner-dismiss" onClick={dismiss}>
        Not now
      </button>

      {failed && (
        <p role="alert" className="continue-banner-error">
          Could not summarize this chat. Please try again.
        </p>
      )}
    </div>
  );
}
