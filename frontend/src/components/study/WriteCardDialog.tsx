import { useEffect, useRef, useState } from "react";
import { createCard } from "../../api";
import { localToday } from "../../services/localDay";
import { CardForm } from "./CardForm";
import { ALREADY_SAVED } from "./signedOut";

// Writing a card of one's own, in a window over the page. Closing it with Esc keeps what was typed for the next
// time; Cancel throws it away.
export function WriteCardDialog({ open, onClose, onSaved }: { open: boolean; onClose: () => void; onSaved: () => void }) {
  const box = useRef<HTMLDialogElement>(null);
  const [draft, setDraft] = useState(0); // a new number = an empty form

  useEffect(() => {
    const dialog = box.current;
    if (!dialog || dialog.open === open) return;

    if (open) {
      if (dialog.showModal) dialog.showModal();
      else dialog.setAttribute("open", ""); // no modal support (jsdom)
      dialog.querySelector("textarea")?.focus();
    } else if (dialog.close) dialog.close();
    else dialog.removeAttribute("open");
  }, [open]);

  const finish = () => {
    setDraft((n) => n + 1);
    onClose();
  };

  return (
    <dialog ref={box} className="study-dialog" aria-label="Write a flashcard" onClose={onClose}>
      <CardForm
        key={draft}
        title="Write a flashcard"
        onCancel={finish}
        onSave={async (card) => {
          if (!(await createCard({ ...card, origin: "own" }, localToday()))) throw new Error(ALREADY_SAVED);
          finish();
          onSaved();
        }}
      />
    </dialog>
  );
}
