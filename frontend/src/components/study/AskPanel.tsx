import { useEffect, useRef, useState } from "react";
import { createCard } from "../../api";
import type { OutsideKind, StudyTalk, StudyTurn } from "../../hooks/useStudyAsk";
import { localToday } from "../../services/localDay";
import type { StudyExtra } from "../../types";
import { withoutCitations } from "../citations";
import { SafeMarkdown } from "../SafeMarkdown";
import { WebSources } from "../WebSourceList";
import { webSources } from "../webSources";
import { CardForm } from "./CardForm";
import { ALREADY_SAVED } from "./signedOut";

const MAX_QUESTION = 1000;

const MODES: { value: StudyExtra; label: string; hint: string }[] = [
  { value: "", label: "My notes", hint: "Answers only from the documents you chose." },
  { value: "web", label: "Notes + web", hint: "Adds a separate part from a web search." },
  { value: "ai", label: "Notes + AI", hint: "Adds a separate part from the AI's own knowledge." },
];

const OUTSIDE: Record<OutsideKind, { title: string; empty: string; ask: string; running: string }> = {
  web: {
    title: "From the web, not from your notes", empty: "Nothing was found on the web, or web search is not available right now.",
    ask: "Search the web", running: "Searching the web…",
  },
  ai: {
    title: "From the AI, not from your notes", empty: "The AI could not write this part. Try again in a moment.",
    ask: "Ask the AI", running: "Asking the AI…",
  },
};
const KINDS: OutsideKind[] = ["web", "ai"];

// A button that turns a text into a flashcard, through a form the user can change first
function KeepAsCard({ question, text, origin, onSaved }: {
  question: string;
  text: string;
  origin: "own" | OutsideKind;
  onSaved: () => void;
}) {
  const [state, setState] = useState<"idle" | "open" | "saved">("idle");

  if (state === "open") {
    return (
      <CardForm
        title="Save as flashcard"
        initial={{ question, answer: withoutCitations(text).trim(), topic: "" }}
        onCancel={() => setState("idle")}
        onSave={async (card) => {
          if (!(await createCard({ ...card, origin }, localToday()))) throw new Error(ALREADY_SAVED);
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

function Turn({ turn, talk, onCardSaved }: { turn: StudyTurn; talk: StudyTalk; onCardSaved: () => void }) {
  const { waiting } = talk;
  const running = waiting && "turnId" in waiting && waiting.turnId === turn.id ? waiting.kind : null;
  // The app's own words (a refusal or a safety message) have no source: there is nothing to keep or explain
  const fixed = turn.covered && turn.sources.length === 0;
  const missing = KINDS.filter((kind) => !turn.outside[kind]?.text);

  return (
    <article className="study-turn" aria-label={turn.question}>
      <p className="study-asked">{turn.question}</p>

      {turn.covered ? (
        <div className="study-reply">
          {!fixed && <p className="study-kicker">From your notes</p>}
          <SafeMarkdown text={turn.answer} sources={turn.sources} />
          {!fixed && <KeepAsCard question={turn.question} text={turn.answer} origin="own" onSaved={onCardSaved} />}
        </div>
      ) : (
        <p className="study-reply study-uncovered">
          <strong>Your notes don't cover this.</strong> Try other words or another document, or look outside your notes.
        </p>
      )}

      {KINDS.map((kind) => {
        const part = turn.outside[kind];
        if (!part) return null;

        return (
          <section key={kind} className="study-outside" aria-label={OUTSIDE[kind].title}>
            <p className="study-kicker">{OUTSIDE[kind].title}</p>
            {part.text ? (
              <>
                <SafeMarkdown text={part.text} sources={part.sources} />
                <WebSources items={webSources(part.text, part.sources)} />
                <KeepAsCard question={turn.question} text={part.text} origin={kind} onSaved={onCardSaved} />
              </>
            ) : (
              <p>{OUTSIDE[kind].empty}</p>
            )}
          </section>
        );
      })}

      {!fixed && (missing.length > 0 || running) && (
        <div className="study-row">
          {missing.map((kind) => (
            <button
              key={kind}
              type="button"
              className="study-button"
              disabled={waiting !== null}
              onClick={() => void talk.addOutside(turn.id, kind)}
            >
              {running === kind ? OUTSIDE[kind].running : kind === "ai" && turn.covered ? "Explain more with AI" : OUTSIDE[kind].ask}
            </button>
          ))}
        </div>
      )}
    </article>
  );
}

// Asking your own questions about the chosen documents. What is not from the notes is only made when asked for,
// and always stands in its own box with its own title.
export function AskPanel({ talk, chosen, onCardSaved }: { talk: StudyTalk; chosen: string[]; onCardSaved: () => void }) {
  const [mode, setMode] = useState<StudyExtra>("");
  const talkBox = useRef<HTMLDivElement>(null);
  const { turns, draft, waiting, error } = talk;
  const asked = waiting && "question" in waiting ? waiting.question : null;
  const seen = turns.length + (asked ? 1 : 0);

  // A new question, and then its answer, start at the top of the window, so the answer is read from its first line
  useEffect(() => {
    if (seen === 0) return;
    const all = talkBox.current?.querySelectorAll(".study-turn");
    all?.[all.length - 1]?.scrollIntoView?.({ block: "start" });
  }, [seen]);

  const none = chosen.length === 0;
  const tooLong = draft.trim().length > MAX_QUESTION;
  const send = () => {
    if (!none && !tooLong) void talk.ask(chosen, mode);
  };

  return (
    <div className="study-ask" ref={talkBox}>
      {turns.length === 0 && !asked && (
        <div className="study-hello">
          <h2>Ask anything about your notes</h2>
          <p>
            Choose documents under Sources, then ask in your own words. The answer comes from your notes and shows where
            each part is written.
          </p>
          <ul>
            <li>Explain this chapter in simple words</li>
            <li>What is the difference between … and …?</li>
            <li>What should I remember for the exam?</li>
          </ul>
        </div>
      )}

      {turns.map((turn) => (
        <Turn key={turn.id} turn={turn} talk={talk} onCardSaved={onCardSaved} />
      ))}

      {asked && (
        <article className="study-turn">
          <p className="study-asked">{asked}</p>
          <p className="study-reply study-waiting" role="status">
            Reading your notes…
          </p>
        </article>
      )}

      <form
        className="study-composer"
        onSubmit={(event) => {
          event.preventDefault();
          send();
        }}
      >
        {error && (
          <p className="study-error" role="alert">
            {error}
          </p>
        )}
        <textarea
          aria-label="Your question"
          name="study-question"
          rows={2}
          placeholder={none ? "First choose a document under Sources" : "Ask a question about your notes"}
          value={draft}
          onChange={(event) => talk.setDraft(event.target.value)}
          onKeyDown={(event) => {
            if (event.key !== "Enter" || event.shiftKey || event.nativeEvent.isComposing) return;
            event.preventDefault();
            send();
          }}
        />
        {tooLong && <p className="study-error">Shorten the question to {MAX_QUESTION} characters.</p>}
        <div className="study-composer-row">
          <fieldset className="study-modes">
            <legend className="sr-only">Where the answer may come from</legend>
            {MODES.map((item) => (
              <label key={item.value} title={item.hint} className={mode === item.value ? "is-on" : ""}>
                <input
                  type="radio"
                  name="study-mode"
                  className="sr-only"
                  checked={mode === item.value}
                  onChange={() => setMode(item.value)}
                />
                {item.label}
              </label>
            ))}
          </fieldset>
          <button
            type="submit"
            className="study-button study-button--main"
            disabled={none || tooLong || waiting !== null || !draft.trim()}
          >
            Ask
          </button>
        </div>
        <p className="study-muted">
          {none ? "Tick at least one document to ask about it." : MODES.find((item) => item.value === mode)?.hint}
        </p>
      </form>
    </div>
  );
}
