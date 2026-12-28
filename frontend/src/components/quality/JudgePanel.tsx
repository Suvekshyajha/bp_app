import { useEffect, useRef, useState } from "react";
import { UnauthorizedError, saveQualityReview } from "../../api";
import { ASKS, VERDICTS, nextToJudge, type QualityQuestion, type QualityRunDetail, type Review } from "../../services/quality";
import { AnswerScores } from "./Scores";

export function Evidence({ item }: { item: QualityQuestion }) {
  return (
    <>
      <div className="quality-pair">
        <div><h4>InfoMate's answer</h4><p className="quality-text">{item.answer}</p></div>
        <div><h4>The right answer</h4><p className="quality-text">{item.reference}</p></div>
      </div>
      <h4>Passages the search found</h4>
      {item.contexts.length === 0 && <p className="system-quiet">The search found nothing.</p>}
      <ol className="quality-passages">
        {item.contexts.map(({ document, text }, index) => (
          <li key={index}>
            <small>{index + 1}. {document}</small>
            <p className="quality-text" tabIndex={0} aria-label={`Passage ${index + 1} from ${document}`}>{text}</p>
          </li>
        ))}
      </ol>
    </>
  );
}

// One answer at a time. The AI's scores are not here before the person has judged: the server does not send them.
export function JudgePanel({ run, startAt, onSaved, onClose, onLogout }: {
  run: QualityRunDetail;
  startAt: string | null; // an answer to judge again; null: the first one not judged
  onSaved: () => void;
  onClose: () => void;
  onLogout: () => void;
}) {
  const [item, setItem] = useState<QualityQuestion | null>(() => run.questions.find(({ id }) => id === startAt) ?? nextToJudge(run.questions, null));
  const [chosen, setChosen] = useState<Partial<Review>>(item?.review ?? {});
  const [saved, setSaved] = useState<QualityQuestion[]>([]); // newer than `run` until that is read again
  const [state, setState] = useState<"choosing" | "saving" | "failed" | "saved">("choosing");
  const heading = useRef<HTMLHeadingElement>(null);
  const questions = run.questions.map((one) => saved.find(({ id }) => id === one.id) ?? one);
  const judged = questions.filter(({ review }) => review !== null).length;

  useEffect(() => {
    heading.current?.focus();
  }, [item?.id]);

  if (!item) {
    return (
      <section className="system-card" aria-label="Judge by hand">
        <h2 ref={heading} tabIndex={-1}>You have judged every answer</h2>
        <div><button type="button" className="study-button study-button--main" onClick={onClose}>See the results</button></div>
      </section>
    );
  }

  const next = nextToJudge(questions, item.id);
  const complete = ASKS.every(({ key }) => chosen[key]);

  const save = async () => {
    setState("saving");

    try {
      const answer = await saveQualityReview(run.id, item.id, chosen as Review);
      setItem(answer);
      setSaved((before) => [...before.filter(({ id }) => id !== answer.id), answer]);
      setState("saved");
      onSaved();
    } catch (failure) {
      if (failure instanceof UnauthorizedError) onLogout();
      else setState("failed");
    }
  };

  const goOn = () => {
    setItem(next);
    setChosen({});
    setState("choosing");
  };

  return (
    <section className="system-card" aria-label="Judge by hand">
      <div className="quality-row">
        <p className="system-quiet">{judged} of {questions.length} judged</p>
        <button type="button" className="study-button" onClick={onClose}>Close</button>
      </div>
      <h2 ref={heading} tabIndex={-1}>{item.question}</h2>
      <Evidence item={item} />

      <div className="quality-choices">
        {ASKS.map(({ key, text }) => (
          <fieldset key={key} disabled={state === "saving" || state === "saved"}>
            <legend>{text}</legend>
            {VERDICTS.map(({ value, label }) => (
              <label key={value}>
                <input type="radio" name={"quality-" + key} checked={chosen[key] === value} onChange={() => setChosen((before) => ({ ...before, [key]: value }))} />
                <span>{label}</span>
              </label>
            ))}
          </fieldset>
        ))}
      </div>

      {run.judge && (
        <div>
          <h3>What the AI judge said</h3>
          {state === "saved" && item.scores && item.review
            ? <AnswerScores scores={item.scores} review={item.review} />
            : <p className="system-quiet">Hidden until you judge it, so it cannot influence you.</p>}
        </div>
      )}

      {state === "failed" && <p className="error-message" role="alert">Not saved. Your choices are still here, so please try again.</p>}
      <p className="sr-only" role="status">{state === "saved" ? "Saved" : ""}</p>
      {state === "saved" ? (
        next ? <div><button type="button" className="study-button study-button--main" onClick={goOn}>Next answer</button></div> : (
          <div className="quality-row">
            <strong>You have judged every answer.</strong>
            <button type="button" className="study-button study-button--main" onClick={onClose}>See the results</button>
          </div>
        )
      ) : (
        <div>
          <button type="button" className="study-button study-button--main" disabled={!complete || state === "saving"} onClick={() => void save()}>
            {state === "saving" ? "Saving…" : "Save"}
          </button>
        </div>
      )}
    </section>
  );
}
