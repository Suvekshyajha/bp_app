import type { StudyCard, StudyGrade } from "../../types";

const GRADES: { grade: StudyGrade; label: string; key: string; hint: string }[] = [
  { grade: "again", label: "Again", key: "1", hint: "I did not know it" },
  { grade: "good", label: "Good", key: "2", hint: "I knew it" },
  { grade: "easy", label: "Easy", key: "3", hint: "Too easy" },
];

// One card: the question, then on request the answer with the passage it came from and where that is.
// Everything shown is text stored with the card; nothing is written here.
export function StudyCardView({
  card,
  revealed,
  busy,
  onReveal,
  onGrade,
}: {
  card: StudyCard;
  revealed: boolean;
  busy: boolean;
  onReveal: () => void;
  onGrade: (grade: StudyGrade) => void;
}) {
  return (
    <article className="study-card" aria-label="Study card">
      <p className="study-question">{card.question}</p>

      {!revealed ? (
        <button type="button" className="study-reveal" onClick={onReveal}>
          Show answer
        </button>
      ) : (
        <>
          <p className="study-answer">{card.answer}</p>
          <blockquote className="study-passage">{card.passage}</blockquote>
          <p className="study-source">
            {card.sourceName}
            {card.page !== null ? " · page " + card.page : ""}
          </p>
          <div className="study-grades" role="group" aria-label="How well did you know it">
            {GRADES.map((g) => (
              <button
                key={g.grade}
                type="button"
                className={"study-grade study-grade-" + g.grade}
                disabled={busy}
                title={g.hint}
                onClick={() => onGrade(g.grade)}
              >
                {g.label} <kbd>{g.key}</kbd>
              </button>
            ))}
          </div>
        </>
      )}
    </article>
  );
}
