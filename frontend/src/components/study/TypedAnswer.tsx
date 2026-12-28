import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { markAnswer, UnauthorizedError } from "../../api";
import { markWord } from "../../services/quizMark";
import type { QuizQuestion } from "../../types";
import { useSignedOut } from "./signedOut";

// The result under a typed answer. The button that led here is gone, so the keyboard goes on from the result.
function Outcome({ right, title, children }: { right: boolean; title: string; children: ReactNode }) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    box.current?.focus();
  }, []);

  return (
    <div ref={box} tabIndex={-1} className={"quiz-reason " + (right ? "is-right" : "is-wrong")}>
      <p role="status">
        <strong>{title}</strong>
      </p>
      {children}
    </div>
  );
}

function Buttons({ empty, busy, onSkip }: { empty: boolean; busy: boolean; onSkip: () => void }) {
  return (
    <div className="study-row">
      <button type="submit" className="study-button study-button--main" disabled={empty || busy}>
        {busy ? "Checking…" : "Check my answer"}
      </button>
      <button type="button" className="study-button" disabled={busy} onClick={onSkip}>
        I don't know
      </button>
    </div>
  );
}

// The missing word, marked here in the browser. A word that means the same can still be counted as right.
export function BlankAnswer({ item, onMarked }: { item: QuizQuestion; onMarked: (right: boolean) => void }) {
  const [typed, setTyped] = useState("");
  const [mark, setMark] = useState<"right" | "slip" | "wrong" | null>(null);
  const [counted, setCounted] = useState(false);

  const show = (result: "right" | "slip" | "wrong") => {
    setMark(result);
    setCounted(result !== "wrong");
    onMarked(result !== "wrong");
  };
  const check = (event: FormEvent) => {
    event.preventDefault();
    if (!mark && typed.trim()) show(markWord(typed, item.answer));
  };

  return (
    <form className="quiz-typed" onSubmit={check}>
      <label>
        The missing word
        <input
          type="text"
          value={typed}
          maxLength={100}
          readOnly={mark !== null}
          autoComplete="off"
          autoCapitalize="off"
          spellCheck={false}
          onChange={(event) => setTyped(event.target.value)}
        />
      </label>
      {mark === null ? (
        <Buttons empty={!typed.trim()} busy={false} onSkip={() => show("wrong")} />
      ) : (
        <Outcome right={counted} title={counted ? "Right!" : "Not quite."}>
          <p>
            {mark === "slip" ? "It is spelled " : "The word in your notes: "}
            <strong>{item.answer}</strong>
          </p>
          {mark !== "right" && typed.trim() && (
            <label className="quiz-point">
              <input
                type="checkbox"
                checked={counted}
                onChange={(event) => {
                  setCounted(event.target.checked);
                  onMarked(event.target.checked);
                }}
              />
              {mark === "slip" ? "Only a typing slip: count it as right" : "My word means the same: count it as right"}
            </label>
          )}
        </Outcome>
      )}
    </form>
  );
}

// A short answer. The model says which key points are there; the student has the last word.
export function ShortAnswer({ item, onMarked }: { item: QuizQuestion; onMarked: (right: boolean) => void }) {
  const [typed, setTyped] = useState("");
  const [there, setThere] = useState<number[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [checked, setChecked] = useState(false); // whether the model marked it
  const signedOut = useSignedOut();

  const show = (points: number[]) => {
    setThere(points);
    onMarked(points.length === item.points.length);
  };
  const check = async (event: FormEvent) => {
    event.preventDefault();
    if (busy || there || !typed.trim()) return;
    setBusy(true);

    try {
      const found = await markAnswer(item.question, item.points, typed.trim());
      setChecked(true);
      show(found);
    } catch (e) {
      if (e instanceof UnauthorizedError) signedOut();
      setError(e instanceof Error && e.message ? e.message : "Your answer could not be marked.");
      show([]);
    } finally {
      setBusy(false);
    }
  };

  return (
    <form className="quiz-typed" onSubmit={(event) => void check(event)}>
      <label>
        Your answer, in one to three sentences
        <textarea
          rows={4}
          value={typed}
          maxLength={2000}
          readOnly={busy || there !== null}
          onChange={(event) => setTyped(event.target.value)}
        />
      </label>
      {there === null ? (
        <Buttons empty={!typed.trim()} busy={busy} onSkip={() => show([])} />
      ) : (
        <Outcome
          right={there.length === item.points.length}
          title={`${there.length} of ${item.points.length} key point${item.points.length === 1 ? "" : "s"}`}
        >
          {error && <p role="alert">{error}</p>}
          <fieldset className="quiz-points">
            <legend>{checked ? "Marked by AI. Change a tick if it is wrong." : "Tick the points you had."}</legend>
            {item.points.map((point, index) => (
              <label key={index} className="quiz-point">
                <input
                  type="checkbox"
                  checked={there.includes(index)}
                  onChange={(event) =>
                    show(event.target.checked ? [...there, index] : there.filter((one) => one !== index))
                  }
                />
                {point}
              </label>
            ))}
          </fieldset>
        </Outcome>
      )}
    </form>
  );
}
