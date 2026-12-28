import { useEffect, useRef, useState } from "react";
import { makeQuiz } from "../../api";
import { useStudyMake } from "../../hooks/useStudyMake";
import type { QuizKind, QuizQuestion } from "../../types";
import { KeepAsCard } from "./KeepAsCard";
import { Passage } from "./Passage";
import { ErrorNote, WaitingNote } from "./StudyNotes";
import { BlankAnswer, ShortAnswer } from "./TypedAnswer";

const COUNTS = [5, 10, 15, 20];
const KINDS: { kind: QuizKind; name: string; about: string }[] = [
  { kind: "choice", name: "Multiple choice", about: "Pick one of four answers. You then see why, and where it is written." },
  { kind: "blank", name: "Fill in the blank", about: "Type the word that is missing from a sentence of your notes. A small spelling slip still counts." },
  { kind: "short", name: "Short answer", about: "Answer in your own words. AI shows which key points you had, and you can correct it." },
];
const GAP = "_____";

// Plain text that Markdown shows as it is
const plain = (text: string) => text.replace(/[\\*_~`]/g, "\\$&");

const kindOf = (item: QuizQuestion): QuizKind =>
  item.options.length > 0 ? "choice" : item.points.length > 0 ? "short" : "blank";

// The right answer as Markdown, for a flashcard and the list of missed questions
function answerOf(item: QuizQuestion): string {
  const kind = kindOf(item);
  if (kind === "short") return item.points.map((point) => `- ${plain(point)}`).join("\n");
  if (kind === "blank") return `**${plain(item.answer)}**\n\n${plain(item.passage)}`;
  return `**${plain(item.options[item.correct])}**\n\n${plain(item.reason || item.passage)}`;
}

function QuestionText({ text }: { text: string }) {
  const [before, ...after] = text.split(GAP);
  if (after.length === 0) return <>{text}</>;
  return (
    <>
      {before}
      <span className="quiz-gap">
        <span className="sr-only">(missing word)</span>
      </span>
      {after.join(GAP)}
    </>
  );
}

function Choices({ item, onMarked }: { item: QuizQuestion; onMarked: (right: boolean) => void }) {
  const [picked, setPicked] = useState<number | null>(null);
  const answered = picked !== null;
  const note = (option: number) =>
    !answered ? "" : option === item.correct ? "Right answer" : option === picked ? "Your answer" : "";
  const look = (option: number) =>
    !answered ? "" : option === item.correct ? " is-right" : option === picked ? " is-wrong" : " is-other";

  return (
    <>
      <ul className="quiz-options">
        {item.options.map((option, index) => (
          <li key={index}>
            {/* Not disabled after the pick: a disabled button would lose the keyboard's place */}
            <button
              type="button"
              className={"quiz-option" + look(index)}
              aria-disabled={answered}
              onClick={() => {
                if (answered) return;
                setPicked(index);
                onMarked(index === item.correct);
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
    </>
  );
}

const ANSWERS = { choice: Choices, blank: BlankAnswer, short: ShortAnswer };

function Question({ item, position, total, onNext }: {
  item: QuizQuestion;
  position: number;
  total: number;
  onNext: (right: boolean) => void;
}) {
  const heading = useRef<HTMLHeadingElement>(null);
  // The button that led here is gone, so reading goes on at the question
  useEffect(() => {
    heading.current?.focus();
  }, []);
  // null = not answered yet. A typed answer can still be corrected until the next question.
  const [right, setRight] = useState<boolean | null>(null);
  const kind = kindOf(item);
  const Answer = ANSWERS[kind];

  return (
    <article className="quiz" aria-label="Quiz question">
      <div className="flash-progress">
        <p className="study-muted">{`Question ${position + 1} of ${total}`}</p>
        <progress max={total} value={position + (right === null ? 0 : 1)} aria-label="Quiz progress" />
      </div>
      {item.topic && <p className="flash-topic">{item.topic}</p>}
      <h2 ref={heading} tabIndex={-1} className="quiz-question">
        <QuestionText text={item.question} />
      </h2>
      <Answer item={item} onMarked={setRight} />
      {right !== null && (
        <>
          <Passage
            passage={item.passage}
            name={item.documentName}
            page={item.page}
            startOpen={kind === "choice" && !item.reason}
          />
          <button type="button" className="study-button study-button--main" onClick={() => onNext(right)}>
            {position + 1 < total ? "Next question" : "See your result"}
          </button>
        </>
      )}
    </article>
  );
}

function Result({ questions, results, onAgain, onNew, onCardSaved }: {
  questions: QuizQuestion[];
  results: boolean[];
  onAgain: (missed: QuizQuestion[]) => void;
  onNew: () => void;
  onCardSaved: () => void;
}) {
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    heading.current?.focus();
  }, []);
  const missed = questions.filter((_, index) => !results[index]);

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
      {questions.some((item) => kindOf(item) === "short") && (
        <p className="study-muted">A short answer counts as correct when it had every key point.</p>
      )}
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
              <p className="study-item-question">
                <QuestionText text={item.question} />
              </p>
              {kindOf(item) === "short" ? (
                <ul>
                  {item.points.map((point, place) => (
                    <li key={place}>{point}</li>
                  ))}
                </ul>
              ) : (
                <p>{kindOf(item) === "blank" ? item.answer : item.options[item.correct]}</p>
              )}
              <KeepAsCard
                question={(kindOf(item) === "blank" ? "Fill in the blank: " : "") + item.question}
                text={answerOf(item)}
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

// A quiz from the ticked documents, in one of three kinds. It lives as long as the page; a missed question can be kept
// as a flashcard.
export function QuizPanel({ chosen, onCardSaved }: { chosen: string[]; onCardSaved: () => void }) {
  const { made: questions, setMade: setQuestions, running, error, make } = useStudyMake<QuizQuestion[]>(
    "The quiz could not be made. Please try again.",
  );
  const [count, setCount] = useState(10);
  const [kind, setKind] = useState<QuizKind>("choice");
  const [round, setRound] = useState(0);
  const [position, setPosition] = useState(0);
  const [results, setResults] = useState<boolean[]>([]);
  const start = (next: QuizQuestion[] | null) => {
    setQuestions(next);
    setRound((n) => n + 1);
    setPosition(0);
    setResults([]);
  };

  if (questions && position < questions.length) {
    return (
      <Question
        key={round + "-" + position}
        item={questions[position]}
        position={position}
        total={questions.length}
        onNext={(right) => {
          setResults((now) => [...now, right]);
          setPosition((n) => n + 1);
        }}
      />
    );
  }

  if (questions) {
    return (
      <Result questions={questions} results={results} onAgain={start} onNew={() => start(null)} onCardSaved={onCardSaved} />
    );
  }

  const none = chosen.length === 0;
  const run = () => void make(() => makeQuiz(chosen, count, kind));

  return (
    <div className="study-hello">
      <h2>Test yourself</h2>
      <p>
        A quiz from the documents you tick under Sources. {KINDS.find((one) => one.kind === kind)?.about}
      </p>
      <fieldset className="study-modes">
        <legend>Kind of quiz</legend>
        {KINDS.map((one) => (
          <label key={one.kind} className={kind === one.kind ? "is-on" : ""}>
            <input
              type="radio"
              name="quiz-kind"
              className="sr-only"
              checked={kind === one.kind}
              disabled={running}
              onChange={() => setKind(one.kind)}
            />
            {one.name}
          </label>
        ))}
      </fieldset>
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
