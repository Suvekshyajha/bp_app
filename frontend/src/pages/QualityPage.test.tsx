import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import * as api from "../api";
import type { QualityQuestion, QualityRun, Review } from "../services/quality";
import { QualityPage } from "./QualityPage";

vi.mock("../api", async (original) => ({
  ...(await original<typeof import("../api")>()), getQualityRuns: vi.fn(), getQualityRun: vi.fn(), saveQualityReview: vi.fn(),
}));

const NONE = { yes: 0, partly: 0, no: 0 };
const SCORES = { faithfulness: 0.91, answer_relevancy: 0.82, context_precision: 0.73, context_recall: 0.64, noise_relevant: 0.15, noise_irrelevant: null, answer_accuracy: null, found: null, cited: null, says_not_found: null };
const RUN: QualityRun = {
  id: "20261228-100000", started: "2026-12-28T10:00:00Z", finished: true, note: "new reranking", judge: "judge-a", question_set: "abc", total: 2, done: 2,
  measures: ["faithfulness", "answer_relevancy", "context_precision", "context_recall", "noise_relevant", "noise_irrelevant"],
  means: {
    faithfulness: { mean: 0.9, scored: 2 }, answer_relevancy: { mean: 0.8, scored: 2 }, context_precision: { mean: 0.7, scored: 2 },
    context_recall: { mean: 0.6, scored: 2 }, noise_relevant: { mean: 0.3, scored: 1 }, noise_irrelevant: { mean: null, scored: 0 }, answer_accuracy: { mean: null, scored: 0 }, found: { mean: null, scored: 0 }, cited: { mean: null, scored: 0 }, says_not_found: { mean: null, scored: 0 },
  },
  hidden: false, reviewed: 0, reviews: { correct: NONE, grounded: NONE, relevant: NONE, found: NONE },
  agreement: { correct: { compared: 0, agree: 0 }, grounded: { compared: 0, agree: 0 }, relevant: { compared: 0, agree: 0 }, found: { compared: 0, agree: 0 } },
};
const ask = (id: string): QualityQuestion => ({
  id, kind: "", question: `Question ${id}?`, answer: `Answer ${id}`, reference: `Right ${id}`, contexts: [{ document: "leave-2025.md", text: `Passage ${id}` }], review: null, scores: null,
});

let runs: QualityRun[];
let questions: QualityQuestion[];
const open = async () => {
  render(<MemoryRouter><QualityPage displayName="Asha" onLogout={vi.fn()} /></MemoryRouter>);
  await screen.findByRole("heading", { name: "Quality", level: 1 });
};
const openTab = async (name: RegExp) => fireEvent.click(await screen.findByRole("tab", { name }));
const judge = async () => {
  await openTab(/^Judge/);
  const button = () => screen.getByRole("button", { name: "Judge by hand" }) as HTMLButtonElement;
  await vi.waitFor(() => expect(button().disabled).toBe(false)); // the answers are here
  fireEvent.click(button());
};
const choose = (name: string, answer: string) => fireEvent.click(within(screen.getByRole("group", { name })).getByRole("radio", { name: answer }));
const chooseAll = () => {
  choose("Is it correct?", "Yes");
  choose("Does it stick to the documents?", "Partly");
  choose("Does it answer the question?", "Yes");
  choose("Did the search find what was needed?", "No");
};

beforeEach(() => {
  runs = [RUN];
  questions = [ask("one"), ask("two")];
  vi.mocked(api.getQualityRuns).mockReset().mockImplementation(async () => runs);
  vi.mocked(api.getQualityRun).mockReset().mockImplementation(async () => ({ ...runs[0], questions }));
  vi.mocked(api.saveQualityReview).mockReset().mockImplementation(async (_run, id, review: Review) => {
    questions = questions.map((one) => (one.id === id ? { ...one, review, scores: SCORES } : one));
    return questions.find((one) => one.id === id)!;
  });
});
afterEach(cleanup);

it("tells the command to run when there are no runs yet", async () => {
  runs = [];
  await open();

  expect(await screen.findByText(/python evaluate_rag\.py/)).toBeTruthy();
});

it("says for every score which way is good, and says when one is missing", async () => {
  await open();
  const tiles = await screen.findByRole("list", { name: "Scores of this run" });
  const tile = (name: string) => within(tiles).getByText(name).closest("li")!;

  expect(tile("Faithfulness").textContent).toMatch(/0\.90.*higher is better/i);
  expect(tile("Noise, useful passages").textContent).toMatch(/0\.30.*lower is better.*1 of 2/i);
  expect(tile("Noise, unrelated passages").textContent).toContain("Not scored");
});

it("calls more noise worse, and says why another test set is not compared", async () => {
  const before = { ...RUN, id: "20261227-100000", means: { ...RUN.means, noise_relevant: { mean: 0.1, scored: 1 } } };
  runs = [RUN, before];
  await open();
  expect(within(await screen.findByRole("list", { name: "Scores of this run" })).getByText("Noise, useful passages").closest("li")!.textContent).toMatch(/0\.20 worse/);

  cleanup();
  runs = [RUN, { ...before, question_set: "xyz" }];
  await open();
  expect(await screen.findByText(/not compared with the run before/i)).toBeTruthy();
  expect(screen.queryByText(/worse/)).toBeNull();
});

it("says how far an unfinished run came", async () => {
  runs = [{ ...RUN, finished: false, done: 1 }];
  await open();

  expect(await screen.findByText(/Not finished: 1 of 2 questions answered/)).toBeTruthy();
});

it("AI scores appear only after the answer is judged", async () => {
  await open();
  await judge();

  expect(screen.getByRole("heading", { name: "Question one?" })).toBeTruthy();
  expect(screen.getByText("Passage one")).toBeTruthy();
  expect(screen.getByText(/Hidden until you judge it/)).toBeTruthy();
  expect(screen.queryByText("0.91")).toBeNull();
  expect((screen.getByRole("button", { name: "Save" }) as HTMLButtonElement).disabled).toBe(true);

  chooseAll();
  fireEvent.click(screen.getByRole("button", { name: "Save" }));

  expect(await screen.findByText("0.91")).toBeTruthy();
  expect(api.saveQualityReview).toHaveBeenCalledWith(RUN.id, "one", { correct: "yes", grounded: "partly", relevant: "yes", found: "no" });
});

it("the next answer not yet judged comes up after saving, with nothing chosen", async () => {
  await open();
  await judge();
  chooseAll();
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  fireEvent.click(await screen.findByRole("button", { name: "Next answer" }));

  expect(document.activeElement).toBe(await screen.findByRole("heading", { name: "Question two?" }));
  expect(screen.getAllByRole("radio").some((one) => (one as HTMLInputElement).checked)).toBe(false);

  chooseAll();
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(await screen.findByText(/You have judged every answer/)).toBeTruthy();
});

it("a failed save keeps the choices and says so", async () => {
  vi.mocked(api.saveQualityReview).mockRejectedValueOnce(new Error("HTTP 502"));
  await open();
  await judge();
  chooseAll();
  fireEvent.click(screen.getByRole("button", { name: "Save" }));

  expect((await screen.findByRole("alert")).textContent).toMatch(/not saved/i);
  expect(screen.getAllByRole("radio").filter((one) => (one as HTMLInputElement).checked)).toHaveLength(4);
});

it("compares person and AI in words, and warns when there are few answers", async () => {
  runs = [{
    ...RUN, reviewed: 2, reviews: { ...RUN.reviews, correct: { yes: 1, partly: 0, no: 1 } },
    agreement: { ...RUN.agreement, grounded: { compared: 2, agree: 1 } },
  }];
  await open();
  await openTab(/^Judge/);
  const part = screen.getByRole("tabpanel");

  expect(part.textContent).toMatch(/1 yes, 0 partly, 1 no/);
  expect(part.textContent).toMatch(/agree on 1 of 2/);
  expect(part.textContent).toMatch(/too few to tell/);
});

it("a run without the AI judge shows no empty scores", async () => {
  runs = [{ ...RUN, judge: null }];
  await open();

  expect(await screen.findByText(/without the AI judge/)).toBeTruthy();
  expect(screen.queryByRole("list", { name: "Scores of this run" })).toBeNull();
  await openTab(/^Judge/);
  expect(screen.getByRole("button", { name: "Judge by hand" })).toBeTruthy();
});

it("a new run that appears while judging does not take the place of the one being judged", async () => {
  await open();
  await judge();
  chooseAll();
  const fresh = { ...RUN, id: "20261229-100000" };
  vi.mocked(api.getQualityRun).mockImplementation(async (id) => ({ ...runs.find((one) => one.id === id)!, questions: id === RUN.id ? questions : [ask("other")] }));
  runs = [fresh, RUN];
  fireEvent.click(screen.getByRole("button", { name: "Save" }));

  expect(await screen.findByText("0.91")).toBeTruthy();
  await vi.waitFor(() => expect(api.getQualityRuns).toHaveBeenCalledTimes(2));
  await new Promise((done) => setTimeout(done, 20));
  expect(screen.getByText("0.91")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Next answer" })).toBeTruthy();
});

it("says why the scores of a very small run are not shown yet", async () => {
  runs = [{ ...RUN, hidden: true }];
  await open();

  expect(await screen.findByText(/hidden until you have judged/)).toBeTruthy();
  expect(screen.queryByRole("list", { name: "Scores of this run" })).toBeNull();
});

it("shows the scores first, and one part at a time", async () => {
  await open();
  expect(await screen.findByRole("list", { name: "Scores of this run" })).toBeTruthy();
  expect(screen.getByRole("button", { name: "Open the report" })).toBeTruthy();
  expect(screen.queryByRole("heading", { name: "Questions" })).toBeNull();

  await openTab(/^Questions/);
  expect(await screen.findByText("Question one?")).toBeTruthy();
  expect(screen.queryByRole("list", { name: "Scores of this run" })).toBeNull();
});

it("goes from tab to tab with the arrow keys", async () => {
  await open();
  const first = await screen.findByRole("tab", { name: "Scores" });
  first.focus();
  fireEvent.keyDown(first, { key: "ArrowLeft" });

  expect(document.activeElement).toBe(screen.getByRole("tab", { name: "All runs" }));
  expect(screen.getByRole("tab", { name: "All runs" }).getAttribute("aria-selected")).toBe("true");
});

it("lists the runs with the main scores, opens the others, and shows the run that is chosen", async () => {
  const before = { ...RUN, id: "20261227-100000", started: "2026-12-27T10:00:00Z", note: "older one", means: { ...RUN.means, faithfulness: { mean: 0.55, scored: 2 } } };
  runs = [RUN, before];
  await open();
  await openTab(/^All runs/);
  const table = within(screen.getByRole("group", { name: "All runs" }));

  expect(table.getByRole("columnheader", { name: "Faithfulness" })).toBeTruthy();
  expect(table.queryByText("Noise, useful passages")).toBeNull();
  fireEvent.click(table.getAllByRole("button", { name: /^Show the other scores/ })[1]);
  expect(table.getByText("Noise, useful passages")).toBeTruthy();

  fireEvent.click(within(table.getByText("older one").closest("tr")!).getAllByRole("button")[0]);
  expect(within(await screen.findByRole("list", { name: "Scores of this run" })).getByText("0.55")).toBeTruthy();
  expect(document.activeElement).toBe(screen.getByRole("tab", { name: "Scores" }));
});
