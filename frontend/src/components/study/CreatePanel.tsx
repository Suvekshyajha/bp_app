import { useEffect, useRef, useState } from "react";
import { useLocation } from "react-router-dom";
import { UnauthorizedError, generateCards } from "../../api";
import { localToday } from "../../services/localDay";
import type { GenerateResult, StudyCounts } from "../../types";
import { MAKE_HASH } from "./makeLink";
import { useSignedOut } from "./signedOut";
import { ErrorNote, WaitingNote } from "./StudyNotes";
import { WriteCardDialog } from "./WriteCardDialog";

const MAX_COUNT = 20;
const DEFAULT_COUNT = 10;

function clampCount(text: string): number {
  const n = Math.floor(Number(text));
  return Number.isFinite(n) && n > 0 ? Math.min(n, MAX_COUNT) : DEFAULT_COUNT;
}

const cards = (n: number) => (n === 1 ? "1 flashcard" : n + " flashcards");

// What is due today, making flashcards from the ticked documents, and writing one yourself
export function CreatePanel({
  chosen,
  counts,
  onMade,
  onReview,
}: {
  chosen: string[];
  counts: StudyCounts;
  onMade: () => void;
  onReview: () => void;
}) {
  const [count, setCount] = useState(String(DEFAULT_COUNT));
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<GenerateResult | null>(null);
  const [error, setError] = useState("");
  const [writing, setWriting] = useState(false);
  const [form, setForm] = useState(false); // the form is made when it is first opened, and then keeps its text
  const [written, setWritten] = useState(false);
  const signedOut = useSignedOut();
  const sending = useRef(false);

  // Coming from "Make flashcards" in the Library: show this part, which is far down on a phone
  const makeBox = useRef<HTMLElement>(null);
  const wanted = useLocation().hash === MAKE_HASH;
  const ready = chosen.length > 0;
  useEffect(() => {
    if (!wanted || !ready) return;
    makeBox.current?.scrollIntoView?.({ block: "center" });
    makeBox.current?.querySelector("button")?.focus({ preventScroll: true });
  }, [wanted, ready]);

  const make = async () => {
    if (sending.current || chosen.length === 0) return;
    sending.current = true;
    setRunning(true);
    setError("");
    setResult(null);

    try {
      const made = await generateCards(chosen, clampCount(count), localToday());
      setResult(made);
      if (made.saved > 0) onMade();
    } catch (e) {
      if (e instanceof UnauthorizedError) signedOut();
      setError(e instanceof Error && e.message ? e.message : "Flashcards could not be made. Please try again.");
    } finally {
      sending.current = false;
      setRunning(false);
    }
  };

  return (
    <aside className="study-side" aria-label="Flashcards">
      <section className="study-panel study-today" aria-labelledby="study-today-title">
        <h2 id="study-today-title">Today</h2>
        <dl>
          <div>
            <dt>To review</dt>
            <dd>{counts.due}</dd>
          </div>
          <div>
            <dt>Done today</dt>
            <dd>{counts.reviewedToday}</dd>
          </div>
        </dl>
        <button type="button" className="study-button study-button--main study-button--wide" disabled={counts.due === 0} onClick={onReview}>
          {counts.due === 0 ? "Nothing to review" : "Start review"}
        </button>
      </section>

      <section ref={makeBox} className="study-panel" aria-labelledby="study-make-title">
        <h2 id="study-make-title">Make flashcards</h2>
        <p className="study-muted">
          {chosen.length === 0
            ? "Tick at least one document under Sources."
            : "From the " + (chosen.length === 1 ? "document" : chosen.length + " documents") + " you ticked. Only your notes are used."}
        </p>
        <label className="study-count">
          How many
          <input type="number" min={1} max={MAX_COUNT} value={count} disabled={running} onChange={(e) => setCount(e.target.value)} onBlur={() => setCount(String(clampCount(count)))} />
        </label>
        <button
          type="button"
          className="study-button study-button--main study-button--wide"
          disabled={running || chosen.length === 0}
          onClick={() => void make()}
        >
          {running ? "Making flashcards…" : "Make flashcards"}
        </button>
        {running && <WaitingNote title="Reading your notes…" />}
        {result && (
          <p className="study-done" role="status">
            {result.saved === 0
              ? "No new flashcards: you already have the ones that fit."
              : cards(result.saved) + " made from " + result.documentNames.join(", ") + "." +
                (result.skipped > 0 ? ` ${result.skipped} skipped: you already have ${result.skipped === 1 ? "it" : "them"}.` : "")}
          </p>
        )}
        {error && !running && <ErrorNote text={error} onRetry={chosen.length > 0 ? () => void make() : undefined} />}
      </section>

      <section className="study-panel" aria-labelledby="study-write-title">
        <h2 id="study-write-title">Your own card</h2>
        <p className="study-muted">Write a question and answer in your own words.</p>
        <button
          type="button"
          className="study-button study-button--wide"
          onClick={() => {
            setWritten(false);
            setForm(true);
            setWriting(true);
          }}
        >
          Write a card
        </button>
        {written && (
          <p className="study-done" role="status">
            Saved as a flashcard.
          </p>
        )}
        {form && (
          <WriteCardDialog
            open={writing}
            onClose={() => setWriting(false)}
            onSaved={() => {
              setWritten(true);
              onMade();
            }}
          />
        )}
      </section>
    </aside>
  );
}
