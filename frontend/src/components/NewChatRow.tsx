import type { MouseEvent } from "react";
import { Link } from "react-router-dom";
import { PlusIcon, TemporaryIcon } from "./Icons";

// The two ways to start: a chat that is kept, and one that is not
export function NewChatRow({ onNew, disabled = false, waiting = false, current, onFollow }: {
  onNew: () => void;
  disabled?: boolean;
  waiting?: boolean; // an answer is being written: leaving now would cut it off
  current?: string;
  onFollow?: (event: MouseEvent, id: string) => void;
}) {
  const inside = <><TemporaryIcon /> Temporary</>;

  return (
    <div className="new-chat-row">
      <button type="button" className="new-chat-button" onClick={onNew} disabled={disabled}><PlusIcon /> New chat</button>
      {waiting ? (
        <button type="button" className="temporary-link" aria-label="Temporary chat" title="Wait for the answer to finish" disabled>{inside}</button>
      ) : (
        <Link
          to="/temporary"
          className="temporary-link"
          aria-label="Temporary chat"
          title="A chat that is not saved"
          aria-current={current === "temporary" ? "page" : undefined}
          onClick={(event) => onFollow?.(event, "temporary")}
        >{inside}</Link>
      )}
    </div>
  );
}
