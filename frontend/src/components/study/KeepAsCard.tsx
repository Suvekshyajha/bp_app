import { useState } from "react";
import { KeepCardForm } from "./KeepCardForm";

// A button that turns a text into a flashcard, through a form the user can change first
export function KeepAsCard({ question, text, origin, onSaved }: {
  question: string;
  text: string;
  origin: "own" | "web" | "ai";
  onSaved: () => void;
}) {
  const [state, setState] = useState<"idle" | "open" | "saved">("idle");

  if (state === "open") {
    return (
      <KeepCardForm
        question={question}
        text={text}
        origin={origin}
        onCancel={() => setState("idle")}
        onSaved={() => {
          setState("saved");
          onSaved();
        }}
      />
    );
  }

  if (state === "saved") {
    return (
      <p className="study-done" role="status">
        Saved as a flashcard.
      </p>
    );
  }

  return (
    <button type="button" className="study-button" onClick={() => setState("open")}>
      Save as flashcard
    </button>
  );
}
