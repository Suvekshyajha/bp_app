import { describe, expect, it } from "vitest";
import { MEASURES, changeOf, inOrder, nextToJudge, scoreText, type QualityQuestion, type QualityRun } from "./quality";

const NONE = { yes: 0, partly: 0, no: 0 };
const run = (mean: Partial<Record<string, number | null>>, more: Partial<QualityRun> = {}): QualityRun => ({
  id: "20261228-100000", started: "2026-12-28T10:00:00Z", finished: true, note: "", judge: "judge-a", question_set: "abc", total: 10, done: 10,
  means: Object.fromEntries(MEASURES.map(({ key }) => [key, { mean: mean[key] ?? null, scored: mean[key] == null ? 0 : 10 }])) as QualityRun["means"],
  measures: MEASURES.map(({ key }) => key), hidden: false, reviewed: 0, reviews: { correct: NONE, grounded: NONE, relevant: NONE, found: NONE },
  agreement: { correct: { compared: 0, agree: 0 }, grounded: { compared: 0, agree: 0 }, relevant: { compared: 0, agree: 0 }, found: { compared: 0, agree: 0 } }, ...more,
});
const measure = (key: string) => MEASURES.find((one) => one.key === key)!;
const question = (id: string, scores: QualityQuestion["scores"], judged = scores !== null): QualityQuestion => ({
  id, kind: "", question: id, answer: "", reference: "", contexts: [], scores, review: judged ? { correct: "yes", grounded: "yes", relevant: "yes", found: "yes" } : null,
});

describe("the change since the run before", () => {
  it("faithfulness going up is better", () => {
    expect(changeOf(measure("faithfulness"), run({ faithfulness: 0.9 }), run({ faithfulness: 0.7 }))).toBe("better");
  });

  it("noise sensitivity going up is worse", () => {
    expect(changeOf(measure("noise_relevant"), run({ noise_relevant: 0.4 }), run({ noise_relevant: 0.1 }))).toBe("worse");
  });

  it("a small move is the same, since scores differ a little between runs", () => {
    expect(changeOf(measure("faithfulness"), run({ faithfulness: 0.83 }), run({ faithfulness: 0.8 }))).toBe("same");
  });

  it("runs with another judge, another test set or not all questions are not compared", () => {
    const now = run({ faithfulness: 0.9 });

    expect(changeOf(measure("faithfulness"), now, run({ faithfulness: 0.5 }, { judge: "judge-b" }))).toBeNull();
    expect(changeOf(measure("faithfulness"), now, run({ faithfulness: 0.5 }, { question_set: "xyz" }))).toBeNull();
    expect(changeOf(measure("faithfulness"), now, run({ faithfulness: 0.5 }, { finished: false, done: 2 }))).toBeNull();
    expect(changeOf(measure("faithfulness"), now, undefined)).toBeNull();

    const fewer = run({ faithfulness: 0.5 });
    fewer.means.faithfulness.scored = 5; // an average over other questions
    expect(changeOf(measure("faithfulness"), now, fewer)).toBeNull();
  });
});

it("a missing score is said in words, never as 0", () => {
  expect(scoreText(null)).toBe("Not scored");
  expect(scoreText(0)).toBe("0.00");
});

it("puts the weakest judged answer first, counting high noise as weak, and the ones not judged last", () => {
  const scores = (faithfulness: number, noise: number) => ({
    faithfulness, answer_relevancy: 1, context_precision: 1, context_recall: null, noise_relevant: noise, noise_irrelevant: 0, answer_accuracy: null, found: null, cited: null, says_not_found: null,
  });

  expect(inOrder([question("hidden", null), question("fine", scores(0.9, 0)), question("noisy", scores(1, 0.8)), question("weak", scores(0.5, 0))]).map(({ id }) => id))
    .toEqual(["noisy", "weak", "fine", "hidden"]);
});

it("finds the next answer without a judgement, going round to the start", () => {
  const all = [question("a", null), question("b", null, true), question("c", null)];

  expect(nextToJudge(all, null)?.id).toBe("a");
  expect(nextToJudge(all, "a")?.id).toBe("c");
  expect(nextToJudge(all, "c")?.id).toBe("a");
  expect(nextToJudge([question("b", null, true)], "b")).toBeNull();
});
