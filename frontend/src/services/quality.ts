// What the Quality page knows about scores: their names, which way is good, and what may be compared.

export type MeasureKey = "faithfulness" | "answer_relevancy" | "answer_accuracy" | "context_precision" | "context_recall"
  | "noise_relevant" | "noise_irrelevant" | "found" | "cited" | "says_not_found";
export type Verdict = "yes" | "partly" | "no";
export type AskKey = "correct" | "grounded" | "relevant" | "found";
export type Review = Record<AskKey, Verdict>;
export type Scores = Record<MeasureKey, number | null>;

export interface QualityRun {
  id: string;
  started: string;
  finished: boolean;
  note: string;
  judge: string | null; // the AI judge's model; null: the answers were only collected
  question_set: string;
  total: number;
  done: number;
  measures: MeasureKey[]; // what this run can have: an older one has fewer
  means: Record<MeasureKey, { mean: number | null; scored: number }>;
  hidden: boolean; // so few answers that the averages would give their scores away before they are judged
  reviewed: number; // answers this administrator has judged
  reviews: Record<AskKey, Record<Verdict, number>>; // this administrator's own
  agreement: Record<AskKey, { compared: number; agree: number }>;
}

export interface QualityQuestion {
  id: string;
  kind: string; // "" in an older run
  question: string;
  answer: string;
  reference: string;
  contexts: { document: string; text: string }[];
  review: Review | null;
  scores: Scores | null; // the server sends none until the answer is judged
}

export type QualityRunDetail = QualityRun & { questions: QualityQuestion[] };

// Every score, also of answers that are not judged yet: only read when the report is opened. The sentences are the server's
export type QualityReport = QualityRun & {
  documents: string[];
  kinds: { kind: string; questions: number; means: Record<MeasureKey, number | null> }[];
  findings: string[];
  method: string[];
  limits: string[];
  questions: (QualityQuestion & { scores: Scores; weak: MeasureKey[] })[];
};

export interface Measure {
  key: MeasureKey;
  name: string;
  about: string;
  lowerIsBetter: boolean;
}

export const MEASURES: Measure[] = [
  { key: "faithfulness", name: "Faithfulness", about: "Does the answer stick to the documents?", lowerIsBetter: false },
  { key: "answer_relevancy", name: "Answer relevancy", about: "Does it answer the question?", lowerIsBetter: false },
  { key: "answer_accuracy", name: "Answer accuracy", about: "Does it agree with the right answer?", lowerIsBetter: false },
  { key: "context_precision", name: "Context precision", about: "Are the useful passages ranked first?", lowerIsBetter: false },
  { key: "context_recall", name: "Context recall", about: "Did the search find everything needed?", lowerIsBetter: false },
  { key: "noise_relevant", name: "Noise, useful passages", about: "How often it gets things wrong from useful passages", lowerIsBetter: true },
  { key: "noise_irrelevant", name: "Noise, unrelated passages", about: "How often unrelated passages mislead it", lowerIsBetter: true },
  { key: "found", name: "Found", about: "Are the passages with the right answer among those found?", lowerIsBetter: false },
  { key: "cited", name: "Cited", about: "Does the answer name those passages?", lowerIsBetter: false },
  { key: "says_not_found", name: "Says there is no answer", about: "Does it say so when the documents hold none?", lowerIsBetter: false },
];

export const measuresOf = (...runs: QualityRun[]) => MEASURES.filter(({ key }) => runs.some((run) => run.measures.includes(key)));

// `like` is the AI score that asks nearly the same
export const ASKS: { key: AskKey; text: string; like: MeasureKey }[] = [
  { key: "correct", text: "Is it correct?", like: "answer_accuracy" },
  { key: "grounded", text: "Does it stick to the documents?", like: "faithfulness" },
  { key: "relevant", text: "Does it answer the question?", like: "answer_relevancy" },
  { key: "found", text: "Did the search find what was needed?", like: "context_recall" },
];

export const VERDICTS: { value: Verdict; label: string }[] = [
  { value: "yes", label: "Yes" }, { value: "partly", label: "Partly" }, { value: "no", label: "No" },
];

// Two runs of the same test differ a little by themselves; a smaller move than this means nothing
const CLEAR = 0.05;
// Under this many answers an agreement says little
export const ENOUGH = 10;

export const scoreText = (score: number | null) => (score === null ? "Not scored" : score.toFixed(2));

export const comparable = (now: QualityRun, before: QualityRun | undefined): before is QualityRun =>
  before !== undefined && now.judge !== null && now.judge === before.judge && now.question_set === before.question_set && now.finished && before.finished;

export function changeOf({ key, lowerIsBetter }: Measure, now: QualityRun, before: QualityRun | undefined): "better" | "worse" | "same" | null {
  if (!comparable(now, before)) return null;

  const [a, b] = [now.means[key].mean, before.means[key].mean];

  if (a === null || b === null) return null;
  if (now.means[key].scored !== before.means[key].scored) return null; // averages over different questions
  if (Math.abs(a - b) < CLEAR) return "same";

  return a > b === lowerIsBetter ? "worse" : "better";
}

// The weakest score of an answer, with noise turned round so that low is always weak
const weakest = ({ scores }: QualityQuestion) =>
  Math.min(...MEASURES.flatMap(({ key, lowerIsBetter }) => {
    const score = scores?.[key] ?? null;
    return score === null ? [] : [lowerIsBetter ? 1 - score : score];
  }));

export const inOrder = (questions: QualityQuestion[]): QualityQuestion[] =>
  questions.map((one) => ({ one, weak: weakest(one) })).sort((a, b) => (a.weak === b.weak ? 0 : a.weak - b.weak)).map(({ one }) => one);

export function nextToJudge(questions: QualityQuestion[], after: string | null): QualityQuestion | null {
  const from = questions.findIndex(({ id }) => id === after) + 1;

  return [...questions.slice(from), ...questions.slice(0, from)].find(({ review, id }) => review === null && id !== after) ?? null;
}

export const whenText = (started: string) => new Date(started).toLocaleString(undefined, { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
