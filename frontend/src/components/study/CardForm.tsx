import { useId, useRef, useState, type FormEvent } from "react";
import { UnauthorizedError } from "../../api";
import type { StudyCardText } from "../../types";
import { useSignedOut } from "./signedOut";

const MAX_QUESTION = 300;
const MAX_ANSWER = 1500;
const MAX_TOPIC = 80;

function problemWith({ question, answer, topic }: StudyCardText): string {
  if (!question || !answer) return "Write a question and an answer.";
  if (question.length > MAX_QUESTION) return `Shorten the question to ${MAX_QUESTION} characters (it has ${question.length}).`;
  if (answer.length > MAX_ANSWER) return `Shorten the answer to ${MAX_ANSWER} characters (it has ${answer.length}).`;
  if (topic.length > MAX_TOPIC) return `Shorten the topic to ${MAX_TOPIC} characters (it has ${topic.length}).`;
  return "";
}

// Writing, keeping or editing one flashcard. What was typed stays when saving fails.
export function CardForm({
  title,
  initial = { question: "", answer: "", topic: "" },
  onSave,
  onCancel,
}: {
  title: string;
  initial?: StudyCardText;
  onSave: (card: StudyCardText) => Promise<void>;
  onCancel: () => void;
}) {
  const [question, setQuestion] = useState(initial.question);
  const [answer, setAnswer] = useState(initial.answer);
  const [topic, setTopic] = useState(initial.topic);
  // An answer that is kept as a card may be too long for one: say so before anything is pressed
  const [error, setError] = useState(() => (initial.question && initial.answer ? problemWith(initial) : ""));
  const [saving, setSaving] = useState(false);
  const sending = useRef(false);
  const signedOut = useSignedOut();
  const id = useId();

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (sending.current) return;

    const card = { question: question.trim(), answer: answer.trim(), topic: topic.trim() };
    const problem = problemWith(card);
    setError(problem);
    if (problem) return;

    sending.current = true;
    setSaving(true);

    try {
      await onSave(card);
    } catch (e) {
      if (e instanceof UnauthorizedError) signedOut();
      setError(e instanceof Error && e.message ? e.message : "The card could not be saved. Please try again.");
    } finally {
      sending.current = false;
      setSaving(false);
    }
  };

  return (
    <form className="study-form" aria-label={title} onSubmit={(event) => void submit(event)}>
      <h3>{title}</h3>
      <label htmlFor={id + "q"}>Question (front)</label>
      <textarea id={id + "q"} rows={2} value={question} onChange={(e) => setQuestion(e.target.value)} />
      <label htmlFor={id + "a"}>Answer (back)</label>
      <textarea id={id + "a"} rows={6} value={answer} onChange={(e) => setAnswer(e.target.value)} />
      <label htmlFor={id + "t"}>Topic (optional)</label>
      <input id={id + "t"} type="text" value={topic} onChange={(e) => setTopic(e.target.value)} />
      <p className="study-muted">In the answer, **two stars** make text bold and a line starting with - makes a point.</p>
      {error && (
        <p className="study-error" role="alert">
          {error}
        </p>
      )}
      <div className="study-row">
        <button type="submit" className="study-button study-button--main" disabled={saving}>
          {saving ? "Saving…" : "Save card"}
        </button>
        <button type="button" className="study-button" onClick={onCancel} disabled={saving}>
          Cancel
        </button>
      </div>
    </form>
  );
}
