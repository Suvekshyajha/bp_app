import { useEffect, useRef } from "react";
import { createCard } from "../../api";
import { localToday } from "../../services/localDay";
import { withoutCitations } from "../citations";
import { CardForm } from "./CardForm";
import { ALREADY_SAVED } from "./signedOut";

// Keeping an answer as a flashcard, on the Study page and in the chat. The user can change it first.
export function KeepCardForm({ question, text, origin, onSaved, onCancel }: {
  question: string;
  text: string;
  origin: "own" | "web" | "ai"; // own = it was written from the user's documents
  onSaved: () => void;
  onCancel: () => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  // In braces, so nothing is returned: newer browsers give a promise back from scrollIntoView, and React would
  // call it as the clean-up when the form closes, which takes the whole page down
  useEffect(() => {
    box.current?.scrollIntoView?.({ block: "nearest" });
  }, []);

  return (
    <div ref={box}>
      <CardForm
        title="Save as flashcard"
        initial={{ question, answer: withoutCitations(text).trim(), topic: "" }}
        onCancel={onCancel}
        onSave={async (card) => {
          if (!(await createCard({ ...card, origin }, localToday()))) throw new Error(ALREADY_SAVED);
          onSaved();
        }}
      />
    </div>
  );
}
