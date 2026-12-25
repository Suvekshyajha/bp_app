import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "../api";
import type { DocumentInfo, QuizQuestion } from "../types";
import { StudyPage } from "./StudyPage";

vi.mock("../api", async (original) => ({
  ...(await original<typeof import("../api")>()),
  getDueCards: vi.fn(),
  getDocuments: vi.fn(),
  createCard: vi.fn(),
  makeQuiz: vi.fn(),
  makeGuide: vi.fn(),
}));
vi.mock("../services/localDay", () => ({ localToday: () => "2026-12-24" }));

afterEach(() => {
  cleanup();
  vi.resetAllMocks();
});

const logout = vi.fn();
const press = (name: string | RegExp) => fireEvent.click(screen.getByRole("button", { name }));
const tab = (name: RegExp) => fireEvent.click(screen.getByRole("tab", { name }));

function question(n: number, extra: Partial<QuizQuestion> = {}): QuizQuestion {
  return {
    topic: "Plants", question: `Question ${n}?`, options: ["Salt", `Sugar ${n}`, "Iron", "Sand"], correct: 1,
    reason: `Because ${n}.`, passage: `Passage ${n}.`, documentName: "bio.pdf", page: 3, ...extra,
  };
}

async function open(name: RegExp, address = "/study?docs=bio") {
  vi.mocked(api.getDueCards).mockResolvedValue({ cards: [], counts: { total: 0, due: 0, new: 0, reviewedToday: 0 } });
  vi.mocked(api.getDocuments).mockResolvedValue([
    { id: "bio", filename: "bio.pdf", status: "ready", createdAt: "2026-11-01T10:00:00Z" } as DocumentInfo,
  ]);
  render(
    <MemoryRouter initialEntries={[address]}>
      <StudyPage displayName="Asha" onLogout={logout} />
    </MemoryRouter>,
  );
  await screen.findByText("bio.pdf");
  tab(name);
}

async function quiz(...questions: QuizQuestion[]) {
  vi.mocked(api.makeQuiz).mockResolvedValue(questions);
  await open(/Quiz/);
  press("Make a quiz");
  await screen.findByRole("heading", { name: questions[0].question });
}

describe("the quiz", () => {
  it("goes on after a missed question is saved, in a browser whose scrollIntoView gives a promise", async () => {
    const scroll = vi.fn(() => Promise.resolve());
    Element.prototype.scrollIntoView = scroll as unknown as typeof Element.prototype.scrollIntoView;

    try {
      vi.mocked(api.createCard).mockResolvedValue(true);
      await quiz(question(1));
      press("Salt");
      press("See your result");
      press("Save as flashcard");
      press("Save card");

      expect(await screen.findByText("Saved as a flashcard.")).toBeTruthy();
      expect(scroll).toHaveBeenCalled();
      expect(screen.getByRole("button", { name: "New quiz" })).toBeTruthy();
    } finally {
      delete (Element.prototype as { scrollIntoView?: unknown }).scrollIntoView;
    }
  });

  it("is made from the ticked documents with the chosen number of questions", async () => {
    vi.mocked(api.makeQuiz).mockResolvedValue([question(1)]);
    await open(/Quiz/);
    fireEvent.click(within(screen.getByRole("group", { name: "How many questions" })).getByRole("radio", { name: "5" }));
    press("Make a quiz");
    await screen.findByText("Question 1 of 1");

    expect(vi.mocked(api.makeQuiz).mock.calls).toEqual([[["bio"], 5]]);
  });

  it("says nothing about the answer until one is picked, then why, with the source on request", async () => {
    await quiz(question(1), question(2));
    expect(document.body.textContent).not.toMatch(/Because|Passage 1|Right answer/);
    press("Salt");

    expect(screen.getByRole("status").textContent).toMatch(/Not quite/);
    expect(screen.getByRole("button", { name: /Sugar 1.*Right answer/ })).toBeTruthy();
    expect(screen.getByRole("button", { name: /Salt.*Your answer/ })).toBeTruthy();
    expect(screen.getByText("Because 1.")).toBeTruthy();
    expect(screen.queryByText("Passage 1.")).toBeNull();
    press("Show source");
    expect(screen.getByText("Passage 1.")).toBeTruthy();
    expect(screen.getByText(/bio\.pdf · page 3/)).toBeTruthy();
  });

  it("shows the passage at once when there is no reason", async () => {
    await quiz(question(1, { reason: "" }));
    press("Sugar 1");

    expect(screen.getByRole("status").textContent).toMatch(/Right/);
    expect(screen.getByText("Passage 1.")).toBeTruthy();
  });

  it("counts only the first pick, gives a score, and offers the missed ones again", async () => {
    await quiz(question(1), question(2));
    press("Salt");
    press(/Sugar 1/);
    press("Next question");
    expect(document.activeElement).toBe(screen.getByRole("heading", { name: "Question 2?" }));
    press("Sugar 2");
    press("See your result");

    expect(screen.getByRole("heading", { name: "You got 1 of 2 right" })).toBeTruthy();
    expect(screen.getByText("Question 1?")).toBeTruthy();
    expect(screen.queryByText("Question 2?")).toBeNull();
    expect(screen.getByText("Correct").parentElement?.textContent).toBe("Correct1");
    expect(screen.getByText("Incorrect").parentElement?.textContent).toBe("Incorrect1");
    press("Practise missed questions");
    expect(screen.getByRole("heading", { name: "Question 1?" })).toBeTruthy();
    expect(screen.getByText("Question 1 of 1")).toBeTruthy();
  });

  it("keeps a missed question as a flashcard", async () => {
    vi.mocked(api.createCard).mockResolvedValue(true);
    await quiz(question(1, { options: ["Salt", "2*3*4", "Iron", "Sand"] }));
    press("Salt");
    press("See your result");
    press("Save as flashcard");
    press("Save card");

    expect(await screen.findByText("Saved as a flashcard.")).toBeTruthy();
    expect(vi.mocked(api.createCard).mock.calls[0][0]).toEqual({
      question: "Question 1?", answer: "**2\\*3\\*4**\n\nBecause 1.", topic: "", origin: "own",
    });
  });

  it("stays where it was when another tab is opened", async () => {
    await quiz(question(1), question(2));
    press("Salt");
    tab(/Ask/);
    tab(/Quiz/);

    expect(screen.getByRole("status").textContent).toMatch(/Not quite/);
  });

  it("cannot be made with nothing ticked, and shows why it failed", async () => {
    await open(/Quiz/, "/study");
    expect((screen.getByRole("button", { name: "Make a quiz" }) as HTMLButtonElement).disabled).toBe(true);
    cleanup();

    vi.mocked(api.makeQuiz).mockRejectedValue(new Error("Could not make a quiz from these notes."));
    await open(/Quiz/);
    press("Make a quiz");
    expect((await screen.findByRole("alert")).textContent).toBe("Could not make a quiz from these notes.");

    vi.mocked(api.makeQuiz).mockResolvedValue([question(1)]);
    press("Try again");
    expect(await screen.findByRole("heading", { name: "Question 1?" })).toBeTruthy();
  });

  it("logs out when the login has ended", async () => {
    vi.mocked(api.makeQuiz).mockRejectedValue(new api.UnauthorizedError());
    await open(/Quiz/);
    press("Make a quiz");

    await waitFor(() => expect(logout).toHaveBeenCalled());
  });
});

describe("the study guide", () => {
  const source = { id: "p1", payload: { document_id: "bio", filename: "bio.pdf", content: "Plants make sugar.", page: 3 } };

  it("shows a formatted guide with its sources and the documents it is from", async () => {
    vi.mocked(api.makeGuide).mockResolvedValue({
      guide: "### Plants\n\n- They make sugar. [C1]", sources: [source], documentNames: ["bio.pdf"], partial: false,
    });
    await open(/Study guide/);
    press("Make a study guide");
    const guide = await screen.findByRole("article", { name: "Study guide" });

    expect(within(guide).getByRole("heading", { name: "Plants" })).toBeTruthy();
    expect(within(guide).getByRole("button", { name: /1/ })).toBeTruthy();
    expect(within(guide).getByText("bio.pdf · page 3").closest("details")?.textContent).toContain("Plants make sugar.");
    expect(within(guide).getByText(/From bio\.pdf/)).toBeTruthy();
    expect(screen.queryByText(/does not cover all/)).toBeNull();
    expect(vi.mocked(api.makeGuide).mock.calls).toEqual([[["bio"]]]);
  });

  it("says when it does not cover all of the notes, and keeps the old guide when a new one fails", async () => {
    vi.mocked(api.makeGuide).mockResolvedValueOnce({ guide: "### Plants", sources: [], documentNames: ["bio.pdf"], partial: true });
    await open(/Study guide/);
    press("Make a study guide");
    expect(await screen.findByText(/does not cover all of your notes yet/)).toBeTruthy();

    vi.mocked(api.makeGuide).mockRejectedValueOnce(new Error("The study guide could not be made just now."));
    press("Make it again");
    expect((await screen.findByRole("alert")).textContent).toMatch(/could not be made/);
    expect(screen.getByRole("heading", { name: "Plants" })).toBeTruthy();
  });
});
