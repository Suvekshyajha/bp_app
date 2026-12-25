import { useEffect, useState } from "react";
import { useModal } from "../hooks/useModal";
import { setAsker, type Question } from "../services/confirm";

type Asked = Question & { answer: (yes: boolean) => void };

function Box({ asked }: { asked: Asked }) {
  const box = useModal();

  return (
    <dialog
      ref={box}
      role="alertdialog"
      className="confirm-window"
      aria-labelledby="confirm-title"
      aria-describedby={asked.text ? "confirm-text" : undefined}
      onCancel={(event) => {
        event.preventDefault();
        asked.answer(false);
      }}
    >
      <h2 id="confirm-title">{asked.title}</h2>
      {asked.text && <p id="confirm-text">{asked.text}</p>}
      <div className="confirm-buttons">
        {/* First, so a stray Enter changes nothing */}
        <button type="button" className="confirm-cancel" onClick={() => asked.answer(false)}>Cancel</button>
        <button type="button" className={"primary-button" + (asked.danger ? " is-danger" : "")} onClick={() => asked.answer(true)}>
          {asked.action}
        </button>
      </div>
    </dialog>
  );
}

// The one window that asks before something is deleted or thrown away (services/confirm.ts)
export function ConfirmDialog() {
  const [asked, setAsked] = useState<Asked | null>(null);

  useEffect(() => {
    let open: Asked | null = null;

    setAsker((question) => {
      if (open) return Promise.resolve(false); // one question at a time

      return new Promise((resolve) => {
        open = {
          ...question,
          answer: (yes) => {
            open = null;
            setAsked(null);
            resolve(yes);
          },
        };
        setAsked(open);
      });
    });

    return () => {
      setAsker(null);
      open?.answer(false);
    };
  }, []);

  return asked && <Box asked={asked} />;
}
