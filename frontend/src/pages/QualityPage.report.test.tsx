import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import * as api from "../api";
import { setAsker } from "../services/confirm";
import { downloadZip } from "../services/journalExport";
import type { QualityReport, QualityRun } from "../services/quality";
import { QualityPage } from "./QualityPage";

vi.mock("../api", async (original) => ({
  ...(await original<typeof import("../api")>()), getQualityRuns: vi.fn(), getQualityRun: vi.fn(), getQualityReport: vi.fn(), downloadQualityReport: vi.fn(),
}));
vi.mock("../services/journalExport", () => ({ downloadZip: vi.fn() }));

const NONE = { yes: 0, partly: 0, no: 0 };
const SCORES = { faithfulness: 0.91, answer_relevancy: 0.82, context_precision: 0.17, context_recall: 0.64, noise_relevant: 0.15, noise_irrelevant: null, answer_accuracy: 0.75, found: 1, cited: 0.5, says_not_found: null };
const mean = (value: number | null) => ({ mean: value, scored: value === null ? 0 : 1 });
const RUN: QualityRun = {
  id: "20261228-100000", started: "2026-12-28T10:00:00Z", finished: true, note: "", judge: "judge-a", question_set: "abc", total: 1, done: 1,
  means: { faithfulness: mean(0.91), answer_relevancy: mean(0.82), context_precision: mean(0.17), context_recall: mean(0.64), noise_relevant: mean(0.15), noise_irrelevant: mean(null), answer_accuracy: mean(0.75), found: mean(1), cited: mean(0.5), says_not_found: mean(null) },
  measures: ["faithfulness", "answer_relevancy", "answer_accuracy", "context_precision", "context_recall", "noise_relevant", "noise_irrelevant", "found", "cited", "says_not_found"],
  hidden: false, reviewed: 0, reviews: { correct: NONE, grounded: NONE, relevant: NONE, found: NONE },
  agreement: { correct: { compared: 0, agree: 0 }, grounded: { compared: 0, agree: 0 }, relevant: { compared: 0, agree: 0 }, found: { compared: 0, agree: 0 } },
};
const REPORT: QualityReport = {
  ...RUN, documents: ["leave.md"], kinds: [{ kind: "Conflicting documents", questions: 1, means: SCORES }], findings: ["Furthest from it: Context precision (0.17)."], method: ["1 question was asked."], limits: ["A small test."],
  questions: [{ id: "one", kind: "Conflicting documents", question: "How many days?", answer: "**25 days** [C1]", reference: "25 days.", contexts: [{ document: "leave.md", text: "25 days of leave" }], review: null, scores: SCORES, weak: ["context_precision"] }],
};
const asked = vi.fn();
const open = async () => {
  render(<MemoryRouter><QualityPage displayName="Asha" onLogout={vi.fn()} /></MemoryRouter>);
  return screen.findByRole("button", { name: "Open the report" });
};

beforeEach(() => {
  vi.mocked(downloadZip).mockReset();
  asked.mockReset().mockResolvedValue(true);
  setAsker(asked);
  vi.mocked(api.getQualityRuns).mockReset().mockResolvedValue([RUN]);
  vi.mocked(api.getQualityRun).mockReset().mockResolvedValue({ ...RUN, questions: [] });
  vi.mocked(api.getQualityReport).mockReset().mockResolvedValue(REPORT);
  vi.mocked(api.downloadQualityReport).mockReset().mockResolvedValue(new Blob(["%PDF"]));
});
afterEach(() => {
  setAsker(null);
  cleanup();
});

it("shows the question, both answers, every score, the passages and how it was tested", async () => {
  fireEvent.click(await open());
  const answers = (await screen.findByRole("heading", { name: "Questions and answers" })).closest("section")!;

  for (const text of ["1. How many days?", "25 days", "25 days.", "25 days of leave", "0.17"]) expect(within(answers).getAllByText(text).length).toBeGreaterThan(0);
  expect(within(screen.getByRole("group", { name: "Scores of each question" })).getAllByText("Weak")).toHaveLength(1);
  expect(screen.getByText("Furthest from it: Context precision (0.17).")).toBeTruthy();
  expect(screen.getByText("1 question was asked.")).toBeTruthy();
  const kinds = within(screen.getByRole("group", { name: "Scores by kind of question" }));
  expect(kinds.getByRole("row", { name: /^Conflicting documents 1 0\.91 0\.82 0\.75/ })).toBeTruthy();
  expect(within(answers).queryByText("Says there is no answer")).toBeNull(); // not for this kind of question

  fireEvent.click(screen.getByRole("button", { name: "Close the report" }));
  expect(screen.getByRole("heading", { name: "You and the AI judge" })).toBeTruthy();
});

it("shows an older run with the scores it has and no kinds", async () => {
  const old: Pick<QualityRun, "measures"> = { measures: ["faithfulness", "answer_relevancy", "context_precision", "context_recall", "noise_relevant", "noise_irrelevant"] };
  vi.mocked(api.getQualityReport).mockResolvedValue({ ...REPORT, ...old, kinds: [] });
  fireEvent.click(await open());

  expect(within(await screen.findByRole("group", { name: "Scores of each question" })).getAllByRole("columnheader")).toHaveLength(7);
  expect(screen.queryByRole("heading", { name: "Scores by kind of question" })).toBeNull();
});

it("asks before it shows scores of answers that are not judged, and reads nothing after a no", async () => {
  asked.mockResolvedValue(false);
  fireEvent.click(await open());
  fireEvent.click(screen.getByRole("button", { name: "Download PDF" }));

  await waitFor(() => expect(asked).toHaveBeenCalledTimes(2));
  expect(api.getQualityReport).not.toHaveBeenCalled();
  expect(api.downloadQualityReport).not.toHaveBeenCalled();
});

it("does not ask when every answer is judged", async () => {
  vi.mocked(api.getQualityRuns).mockResolvedValue([{ ...RUN, reviewed: 1 }]);
  await open();
  fireEvent.click(screen.getByRole("button", { name: "Download PDF" }));

  await waitFor(() => expect(downloadZip).toHaveBeenCalledWith("infomate-quality-20261228-100000.pdf", expect.any(Blob)));
  expect(asked).not.toHaveBeenCalled();
});

it("says when the PDF could not be made, and lets it be tried again", async () => {
  vi.mocked(api.downloadQualityReport).mockRejectedValueOnce(new Error("no"));
  await open();
  fireEvent.click(screen.getByRole("button", { name: "Download PDF" }));

  expect((await screen.findByRole("alert")).textContent).toContain("could not be made");
  expect((screen.getByRole("button", { name: "Download PDF" }) as HTMLButtonElement).disabled).toBe(false);
});
