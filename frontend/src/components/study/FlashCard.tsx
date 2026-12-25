import type { StudyCard, StudyGrade } from "../../types";
import { SafeMarkdown } from "../SafeMarkdown";
import { Passage } from "./Passage";
import { RateIt } from "./RateIt";

const GRADES: { grade: StudyGrade; label: string; key: string; hint: string }[] = [
  { grade: "again", label: "Again", key: "1", hint: "I did not know it" },
  { grade: "good", label: "Good", key: "2", hint: "I knew it" },
  { grade: "easy", label: "Easy", key: "3", hint: "Too easy" },
];

// Where the card came from: the text behind it (on request), or that it is not from the notes
export function CardSource({ card }: { card: StudyCard }) {
  if (card.origin === "own") return <p className="study-muted">Saved by you</p>;
  if (card.origin === "web") return <p className="study-outside-note">From the web, not from your notes</p>;
  if (card.origin === "ai") return <p className="study-outside-note">From the AI, not from your notes</p>;

  return <Passage passage={card.passage} name={card.sourceName} page={card.page} />;
}

// One large card. The answer is not in the page at all until the card is turned (a click, Space or Enter).
// Give it the card's id as key, so the next card starts with its source closed.
export function FlashCard({
  card,
  position,
  total,
  revealed,
  onReveal,
  onGrade,
}: {
  card: StudyCard;
  position: number;
  total: number;
  revealed: boolean;
  onReveal: () => void;
  onGrade: (grade: StudyGrade) => void;
}) {
  return (
    <div className="flash-area">
      <div className="flash-progress">
        <span className="study-muted" aria-label={`Card ${position} of ${total}`}>{`${position} / ${total}`}</span>
        <progress value={position - 1} max={total} aria-label="Cards done" />
      </div>

      <article className={"flash" + (revealed ? " is-back" : "")} aria-label="Flashcard" onClick={revealed ? undefined : onReveal}>
        {card.topic && <p className="flash-topic">{card.topic}</p>}
        <h2 className="flash-question">{card.question}</h2>

        {revealed ? (
          <div className="flash-back">
            <SafeMarkdown text={card.answer} />
            <CardSource card={card} />
            {card.origin === "notes" && <RateIt kind="card" id={card.id} />}
          </div>
        ) : (
          <button type="button" className="study-button study-button--main flash-turn">
            Show answer
          </button>
        )}
      </article>

      {revealed ? (
        <div className="flash-grades" role="group" aria-label="How well did you know it?">
          {GRADES.map((item) => (
            <button key={item.grade} type="button" className={"flash-grade flash-grade--" + item.grade} onClick={() => onGrade(item.grade)}>
              <strong>
                {item.label} <kbd>{item.key}</kbd>
              </strong>
              <span>{item.hint}</span>
            </button>
          ))}
        </div>
      ) : (
        <p className="study-muted flash-hint">
          Think of the answer first, then turn the card: click it or press <kbd>Space</kbd>.
        </p>
      )}
    </div>
  );
}
