import { useEffect, useRef, useState } from "react";
import { makeQuiz } from "../../api";
import { useStudyMake } from "../../hooks/useStudyMake";
import type { QuizQuestion } from "../../types";
import { KeepAsCard } from "./KeepAsCard";
import { Passage } from "./Passage";
import { ErrorNote, WaitingNote } from "./StudyNotes";

const COUNTS = [5, 10, 15, 20];

// Plain text that Markdown shows as it is
const plain = (text: string) => text.replace(/[\\*_~`]/g, "\\$&");

function Question({ item, position, total, picked, onPick, onNext }: {
  item: QuizQuestion;
  position: number;
  total: number;
  picked: number | null;
  onPick: (option: number) => void;
  onNext: () => void;
}) {
  const heading = useRef<HTMLHeadingElement>(null);
  // The button that led here is gone, so reading goes on at the question
  useEffect(() => {
    heading.current?.focus();
  }, []);

  const answered = picked !== null;
  const note = (option: number) =>
    !answered ? "" : option === item.correct ? "Right answer" : option === picked ? "Your answer" : "";
  const look = (option: number) =>
    !answered ? "" : option === item.correct ? " is-right" : option === picked ? " is-wrong" : " is-other";

  return (
    <article className="quiz" aria-label="Quiz question">
      <div className="flash-progress">
        <p className="study-muted">{`Question ${position + 1} of ${total}`}</p>
        <progress max={total} value={position + (answered ? 1 : 0)} aria-label="Quiz progress" />
      </div>
      {item.topic && <p className="flash-topic">{item.topic}</p>}
      <h2 ref={heading} tabIndex={-1} className="quiz-question">
        {item.question}
      </h2>
      <ul className="quiz-options">
        {item.options.map((option, index) => (
          <li key={index}>
            {/* Not disabled after the pick: a disabled button would lose the keyboard's place */}
            <button
              type="button"
              className={"quiz-option" + look(index)}
              aria-disabled={answered}
              onClick={() => {
                if (!answered) onPick(index);
              }}
            >
              <i aria-hidden="true">{"ABCD"[index]}</i>
              <span>{option}</span>
              {note(index) && <strong>{note(index)}</strong>}
            </button>
          </li>
        ))}
      </ul>
      <div role="status">
        {answered && (
          <div className={"quiz-reason " + (picked === item.correct ? "is-right" : "is-wrong")}>
            <p>
              <strong>{picked === item.correct ? "Right!" : "Not quite."}</strong>
            </p>
            {item.reason && <p>{item.reason}</p>}
          </div>
        )}
      </div>
      {answered && (
        <>
          <Passage passage={item.passage} name={item.documentName} page={item.page} startOpen={!item.reason} />
          <button type="button" className="study-button study-button--main" onClick={onNext}>
            {position + 1 < total ? "Next question" : "See your result"}
          </button>
        </>
      )}
    </article>
  );
}

function Result({ questions, picks, onAgain, onNew, onCardSaved }: {
  questions: QuizQuestion[];
  picks: number[];
  onAgain: (missed: QuizQuestion[]) => void;
  onNew: () => void;
  onCardSaved: () => void;
}) {
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    heading.current?.focus();
  }, []);
  const missed = questions.filter((item, index) => picks[index] !== item.correct);

  return (
    <div className="quiz">
      <h2 ref={heading} tabIndex={-1} className="quiz-question">
        {`You got ${questions.length - missed.length} of ${questions.length} right`}
      </h2>
      <dl className="quiz-score">
        <div className="is-right">
          <dt>Correct</dt>
          <dd>{questions.length - missed.length}</dd>
        </div>
        <div className="is-wrong">
          <dt>Incorrect</dt>
          <dd>{missed.length}</dd>
        </div>
      </dl>
      <p className="study-muted">
        {missed.length === 0
          ? "You know these notes well."
          : "Look at the ones you missed, and keep them as flashcards to see them again."}
      </p>
      <div className="study-row">
        {missed.length > 0 && (
          <button type="button" className="study-button study-button--main" onClick={() => onAgain(missed)}>
            Practise missed questions
          </button>
        )}
        <button type="button" className="study-button" onClick={onNew}>
          New quiz
        </button>
      </div>
      {missed.length > 0 && (
        <ul className="quiz-missed">
          {missed.map((item, index) => (
            <li key={index}>
              <p className="study-item-question">{item.question}</p>
              <p>{item.options[item.correct]}</p>
              <KeepAsCard
                question={item.question}
                text={`**${plain(item.options[item.correct])}**\n\n${plain(item.reason || item.passage)}`}
                origin="own"
                onSaved={onCardSaved}
              />
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

// A multiple-choice quiz from the ticked documents. It lives as long as the page; a missed question can be kept
// as a flashcard.
export function QuizPanel({ chosen, onCardSaved }: { chosen: string[]; onCardSaved: () => void }) {
  const { made: questions, setMade: setQuestions, running, error, make } = useStudyMake<QuizQuestion[]>(
    "The quiz could not be made. Please try again.",
  );
  const [count, setCount] = useState(10);
  const [round, setRound] = useState(0);
  const [position, setPosition] = useState(0);
  const [picks, setPicks] = useState<number[]>([]);
  const start = (next: QuizQuestion[] | null) => {
    setQuestions(next);
    setRound((n) => n + 1);
    setPosition(0);
    setPicks([]);
  };

  if (questions && position < questions.length) {
    return (
      <Question
        key={round + "-" + position}
        item={questions[position]}
        position={position}
        total={questions.length}
        picked={picks[position] ?? null}
        onPick={(option) => setPicks((now) => [...now, option])}
        onNext={() => setPosition((n) => n + 1)}
      />
    );
  }

  if (questions) {
    return (
      <Result questions={questions} picks={picks} onAgain={start} onNew={() => start(null)} onCardSaved={onCardSaved} />
    );
  }

  const none = chosen.length === 0;
  const run = () => void make(() => makeQuiz(chosen, count));

  return (
    <div className="study-hello">
      <h2>Test yourself</h2>
      <p>
        A multiple-choice quiz from the documents you tick under Sources. After each answer you see why, and where it
        is written.
      </p>
      <div className="study-row study-start">
        <fieldset className="study-modes">
          <legend>How many questions</legend>
          {COUNTS.map((n) => (
            <label key={n} className={count === n ? "is-on" : ""}>
              <input
                type="radio"
                name="quiz-count"
                className="sr-only"
                checked={count === n}
                disabled={running}
                onChange={() => setCount(n)}
              />
              {n}
            </label>
          ))}
        </fieldset>
        <button
          type="button"
          className="study-button study-button--main"
          disabled={none || running}
          onClick={run}
        >
          {running ? "Making your quiz…" : "Make a quiz"}
        </button>
      </div>
      {none && <p className="study-muted">Tick at least one document first.</p>}
      {running && <WaitingNote title="Reading your notes…" />}
      {error && !running && <ErrorNote text={error} onRetry={none ? undefined : run} />}
    </div>
  );
}
