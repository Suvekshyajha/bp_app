import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "../api";
import type { DocumentInfo, StudyCard } from "../types";
import { StudyPage } from "./StudyPage";

vi.mock("../api", async (original) => ({
  ...(await original<typeof import("../api")>()),
  getDueCards: vi.fn(),
  reviewCard: vi.fn(),
  generateCards: vi.fn(),
  getDocuments: vi.fn(),
  getCards: vi.fn(),
  createCard: vi.fn(),
  updateCard: vi.fn(),
  deleteCard: vi.fn(),
}));
vi.mock("../services/localDay", () => ({ localToday: () => "2026-12-24" }));

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.resetAllMocks();
});

const logout = vi.fn();
const click = (element: HTMLElement) => fireEvent.click(element);
const button = (name: string | RegExp) => screen.getByRole("button", { name }) as HTMLButtonElement;
const tab = (name: RegExp) => click(screen.getByRole("tab", { name }));

function card(id: string, extra: Partial<StudyCard> = {}): StudyCard {
  return {
    id, documentId: "d1", sourceName: "Biology.pdf", chunkIndex: 0, page: 3, topic: "Plants", origin: "notes",
    passage: "Photosynthesis makes sugar.", question: "What does photosynthesis make? (" + id + ")",
    answer: "**Sugar.**\n\n- It needs light", dueOn: "2026-12-24", reps: 0, ...extra,
  };
}

const doc = (id: string) => ({ id, filename: id + ".pdf", status: "ready", createdAt: "2026-11-01T10:00:00Z" }) as DocumentInfo;

function open(cards: StudyCard[], address = "/study") {
  vi.mocked(api.getDueCards).mockResolvedValue({
    cards, counts: { total: cards.length, due: cards.length, new: cards.length, reviewedToday: 0 },
  });
  vi.mocked(api.getDocuments).mockResolvedValue([doc("bio"), doc("chem")]);
  render(
    <MemoryRouter initialEntries={[address]}>
      <StudyPage displayName="Asha" onLogout={logout} />
    </MemoryRouter>,
  );
}

async function review(cards: StudyCard[]) {
  open(cards);
  tab(/Review/);
  await screen.findByText(/\(a\)/);
}

describe("reviewing", () => {
  it("shows the topic and the question, and the answer is nowhere in the page", async () => {
    await review([card("a")]);

    expect(screen.getByText("Plants")).toBeTruthy();
    expect(screen.getByRole("heading", { name: /What does photosynthesis make/ })).toBeTruthy();
    expect(document.body.textContent).not.toMatch(/Sugar|makes sugar|Biology/);
    expect(screen.queryByRole("button", { name: /^Good/ })).toBeNull();
  });

  it("turns on a click anywhere on the card and shows a formatted answer", async () => {
    await review([card("a")]);
    click(screen.getByRole("heading", { name: /\(a\)/ }));

    expect(screen.getByText("Sugar.").tagName).toBe("STRONG");
    expect(screen.getByText("It needs light").tagName).toBe("LI");
    for (const name of [/^Again/, /^Good/, /^Easy/]) expect(button(name)).toBeTruthy();
  });

  it("keeps the source closed until it is asked for", async () => {
    await review([card("a")]);
    click(button("Show answer"));
    expect(screen.queryByText("Photosynthesis makes sugar.")).toBeNull();
    click(button("Show source"));

    expect(screen.getByText("Photosynthesis makes sugar.")).toBeTruthy();
    expect(screen.getByText(/Biology\.pdf · page 3/)).toBeTruthy();
  });

  it.each([
    ["own", "Saved by you"], ["web", "From the web, not from your notes"], ["ai", "From the AI, not from your notes"],
  ] as const)("says where a card with origin %s came from", async (origin, text) => {
    await review([card("a", { origin, passage: "" })]);
    click(button("Show answer"));

    expect(within(screen.getByRole("article", { name: "Flashcard" })).getByText(text)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Show source" })).toBeNull();
  });

  it("still shows a card from before: no topic, a plain answer, a long passage, no page", async () => {
    await review([card("a", { topic: "", answer: "Sugar from light.", passage: "word ".repeat(600), page: null })]);
    click(button("Show answer"));
    click(button("Show source"));

    expect(screen.getByText("Sugar from light.")).toBeTruthy();
    expect(screen.getByText("Biology.pdf")).toBeTruthy();
  });

  it("grades, moves to the next card with its answer hidden, and counts", async () => {
    vi.mocked(api.reviewCard).mockResolvedValue(card("a"));
    await review([card("a"), card("b")]);
    expect(screen.getByText("1 / 2")).toBeTruthy();
    click(button("Show answer"));
    click(button("Show source"));
    click(button(/^Good/));

    expect(await screen.findByText(/\(b\)/)).toBeTruthy();
    expect(api.reviewCard).toHaveBeenCalledWith("a", "good", "2026-12-24");
    expect(screen.getByText("2 / 2")).toBeTruthy();
    expect(document.body.textContent).not.toMatch(/Sugar|Biology/);
  });

  it.each([" ", "Enter"])("works from the keyboard: %j turns the card, 1 2 3 grade", async (key) => {
    vi.mocked(api.reviewCard).mockResolvedValue(card("a"));
    await review([card("a"), card("b")]);

    fireEvent.keyDown(window, { key: "3" });
    expect(api.reviewCard).not.toHaveBeenCalled();
    fireEvent.keyDown(window, { key });
    await screen.findByText("Sugar.");
    fireEvent.keyDown(window, { key: "3" });

    await waitFor(() => expect(api.reviewCard).toHaveBeenCalledWith("a", "easy", "2026-12-24"));
    await screen.findByText(/\(b\)/);
  });

  it("leaves the keys alone in a field and on another tab", async () => {
    await review([card("a")]);
    fireEvent.keyDown(screen.getByLabelText("How many"), { key: " " });
    expect(screen.queryByText("Sugar.")).toBeNull();

    tab(/Ask/);
    fireEvent.keyDown(window, { key: " " });
    tab(/Review/);
    expect(screen.queryByText("Sugar.")).toBeNull();
  });

  it("does not grade the card behind an open window", async () => {
    await review([card("a")]);
    click(button("Show answer"));
    click(button("Write a card"));
    fireEvent.keyDown(button("Cancel"), { key: "3" });
    expect(api.reviewCard).not.toHaveBeenCalled();
  });

  it("adds its key listener once, so no key press can land on a stale one", async () => {
    // A listener that is taken off and put back after every render leaves a gap in which the screen already shows
    // the new card but the attached listener still believes there is none: a quick key press is ignored (this
    // failed now and then on a slow CI runner). One listener that reads the newest state has no such gap.
    const add = vi.spyOn(window, "addEventListener");
    const keydowns = () => add.mock.calls.filter(([type]) => type === "keydown").length;
    vi.mocked(api.reviewCard).mockResolvedValue(card("a"));
    await review([card("a"), card("b")]);
    const first = keydowns();

    click(button("Show answer"));
    click(button(/^Good/));
    await screen.findByText(/\(b\)/);

    expect(first).toBeGreaterThan(0);
    expect(keydowns()).toBe(first);
  });

  it("shows the error and keeps the card when a review fails", async () => {
    vi.mocked(api.reviewCard).mockRejectedValue(new Error("Study cards are unavailable. Please try again."));
    await review([card("a")]);
    click(button("Show answer"));
    click(button(/^Good/));

    expect((await screen.findByRole("alert")).textContent).toMatch(/unavailable/i);
    expect(screen.getByText("Sugar.")).toBeTruthy();
  });

  it("goes on with the next card when this one was deleted somewhere else", async () => {
    vi.mocked(api.reviewCard).mockRejectedValue(new api.NotFoundError());
    await review([card("a"), card("b")]);
    vi.mocked(api.getDueCards).mockResolvedValue({ cards: [card("b")], counts: { total: 1, due: 1, new: 1, reviewedToday: 0 } });
    click(button("Show answer"));
    click(button(/^Good/));

    expect(await screen.findByText(/\(b\)/)).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("logs out when the login has ended", async () => {
    vi.mocked(api.reviewCard).mockRejectedValue(new api.UnauthorizedError());
    await review([card("a")]);
    click(button("Show answer"));
    click(button(/^Good/));

    await waitFor(() => expect(logout).toHaveBeenCalled());
  });

  it("says what to do when there are no cards", async () => {
    open([]);
    tab(/Review/);

    expect(await screen.findByText(/No flashcards yet/)).toBeTruthy();
    expect(button("Nothing to review").disabled).toBe(true);
  });
});

describe("making flashcards", () => {
  it("sends every ticked document once, and shows what was made", async () => {
    let finish: (r: { saved: number; skipped: number; documentNames: string[] }) => void = () => undefined;
    vi.mocked(api.generateCards).mockReturnValue(new Promise((resolve) => (finish = resolve)));
    open([], "/study?docs=bio,chem");
    await screen.findByText(/From the 2 documents you ticked/);
    fireEvent.change(screen.getByLabelText("How many"), { target: { value: "500" } });
    const make = button("Make flashcards");
    click(make);
    click(make);

    expect(vi.mocked(api.generateCards).mock.calls).toEqual([[["bio", "chem"], 20, "2026-12-24"]]);
    vi.mocked(api.getDueCards).mockResolvedValue({ cards: [card("n")], counts: { total: 1, due: 1, new: 1, reviewedToday: 0 } });
    finish({ saved: 4, skipped: 2, documentNames: ["bio.pdf", "chem.pdf"] });

    expect(await screen.findByText("4 flashcards made from bio.pdf, chem.pdf. 2 skipped: you already have them.")).toBeTruthy();
    await waitFor(() => expect(button("Start review").disabled).toBe(false));
    click(button("Start review"));
    expect(await screen.findByText(/\(n\)/)).toBeTruthy();
  });

  it("is ready to press when coming from the Library, but makes nothing by itself", async () => {
    open([], "/study?docs=bio#make");
    await screen.findByText(/From the document you ticked/);

    await waitFor(() => expect(document.activeElement).toBe(button("Make flashcards")));
    expect(api.generateCards).not.toHaveBeenCalled();
  });

  it("cannot be pressed with nothing ticked", async () => {
    open([]);
    await screen.findByText("Tick at least one document under Sources.");

    expect(button("Make flashcards").disabled).toBe(true);
  });

  it("shows the plain error from a refused run and lets the user try again", async () => {
    vi.mocked(api.generateCards).mockRejectedValue(new Error("Could not make flashcards from these notes. Try other documents."));
    open([], "/study?docs=bio");
    await screen.findByText(/From the document you ticked/);
    click(button("Make flashcards"));

    expect((await screen.findByRole("alert")).textContent).toMatch(/Could not make flashcards/);
    expect(button("Make flashcards").disabled).toBe(false);
  });

  it("saves a card the user writes", async () => {
    vi.mocked(api.createCard).mockResolvedValue(true);
    open([]);
    click(button("Write a card"));
    click(button("Save card"));
    expect(screen.getByRole("alert").textContent).toBe("Write a question and an answer.");

    fireEvent.change(screen.getByLabelText("Question (front)"), { target: { value: "Mine? " } });
    fireEvent.change(screen.getByLabelText("Answer (back)"), { target: { value: "Yes." } });
    click(button("Save card"));

    expect(await screen.findByText("Saved as a flashcard.")).toBeTruthy();
    expect(api.createCard).toHaveBeenCalledWith({ question: "Mine?", answer: "Yes.", topic: "", origin: "own" }, "2026-12-24");
  });
});

describe("finding the way", () => {
  it("keeps what was typed in a new card when its window is closed with Esc, and Cancel throws it away", async () => {
    open([]);
    click(button("Write a card"));
    const typed = () => screen.getByLabelText("Question (front)", { selector: "textarea" }) as HTMLTextAreaElement;
    fireEvent.change(typed(), { target: { value: "Half" } });
    fireEvent(screen.getByRole("dialog"), new Event("close"));
    click(button("Write a card"));
    expect(typed().value).toBe("Half");
    click(button("Cancel"));
    click(button("Write a card"));
    expect(typed().value).toBe("");
  });

  it("goes from tab to tab with the arrow keys", async () => {
    open([]);
    fireEvent.keyDown(screen.getByRole("tab", { name: "Ask" }), { key: "ArrowRight" });
    expect(document.activeElement).toBe(screen.getByRole("tab", { name: "Review", selected: true }));
    fireEvent.keyDown(document.activeElement!, { key: "ArrowLeft" });
    fireEvent.keyDown(document.activeElement!, { key: "ArrowLeft" });
    expect(document.activeElement).toBe(screen.getByRole("tab", { name: "All cards", selected: true }));
  });

  it("offers other ways to study when nothing is due", async () => {
    vi.mocked(api.getDueCards).mockResolvedValue({ cards: [], counts: { total: 3, due: 0, new: 0, reviewedToday: 3 } });
    vi.mocked(api.getDocuments).mockResolvedValue([]);
    render(<MemoryRouter initialEntries={["/study"]}><StudyPage displayName="Asha" onLogout={logout} /></MemoryRouter>);
    tab(/Review/);
    expect(await screen.findByText("You're done for today")).toBeTruthy();
    click(button("Take a quiz"));
    expect(screen.getByRole("tab", { name: "Quiz", selected: true })).toBeTruthy();
    expect(screen.getByText("No documents yet")).toBeTruthy();
    expect(within(screen.getByRole("region", { name: "Sources" })).getByRole("link", { name: "Library" })).toBeTruthy();
  });

  it("puts an example question in the box, to change before asking", async () => {
    open([], "/study?docs=bio");
    click(button("What should I remember for the exam?"));

    const box = screen.getByLabelText("Your question") as HTMLTextAreaElement;
    expect(box.value).toBe("What should I remember for the exam?");
    expect(document.activeElement).toBe(box);
  });

  it("tells ready, unfinished and failed documents apart in words", async () => {
    vi.mocked(api.getDueCards).mockResolvedValue({ cards: [], counts: { total: 0, due: 0, new: 0, reviewedToday: 0 } });
    vi.mocked(api.getDocuments).mockResolvedValue([doc("a"), { ...doc("b"), status: "processing" }, { ...doc("c"), status: "failed" }] as DocumentInfo[]);
    render(<MemoryRouter initialEntries={["/study"]}><StudyPage displayName="Asha" onLogout={logout} /></MemoryRouter>);

    const box = async (name: RegExp) => (await screen.findByRole("checkbox", { name })) as HTMLInputElement;
    expect((await box(/a\.pdf.*Ready/)).disabled).toBe(false);
    expect((await box(/b\.pdf.*Processing/)).disabled).toBe(true);
    expect((await box(/c\.pdf.*Could not be read/)).disabled).toBe(true);
    expect(screen.getByText("Processing your document…")).toBeTruthy();
  });
});

describe("all cards", () => {
  async function list(cards: StudyCard[], address?: string) {
    vi.mocked(api.getCards).mockImplementation((id = "") => Promise.resolve(id ? cards.filter((c) => c.documentId === id) : cards));
    open([], address);
    tab(/All cards/);
    await screen.findByText(cards.length === 1 ? "1 card" : cards.length + " cards");
  }

  it("shows every card, or only those of the ticked documents", async () => {
    await list([card("a", { documentId: "bio" }), card("b", { documentId: "own" })], "/study?docs=bio");
    click(await screen.findByRole("radio", { name: "From ticked documents" }));

    await screen.findByText("1 card");
    expect(screen.getByText(/\(a\)/)).toBeTruthy();
    expect(screen.queryByText(/\(b\)/)).toBeNull();
    expect(api.getCards).toHaveBeenLastCalledWith("bio");
  });

  it("edits a card in its place", async () => {
    vi.mocked(api.updateCard).mockResolvedValue(card("a", { question: "Changed?" }));
    await list([card("z"), card("a"), card("b")]);
    click(screen.getAllByRole("button", { name: "Edit", hidden: true })[1]);
    fireEvent.change(screen.getByLabelText("Question (front)"), { target: { value: "Changed?" } });
    click(button("Save card"));

    await screen.findByText("Changed?");
    expect(vi.mocked(api.updateCard).mock.calls[0]).toEqual([
      "a", { question: "Changed?", answer: "**Sugar.**\n\n- It needs light", topic: "Plants" },
    ]);
    const order = [...document.querySelectorAll(".study-item-question")].map((e) => e.textContent);
    expect(order.map((t) => t?.slice(-4))).toEqual([" (z)", "ged?", " (b)"]);
  });

  it("keeps what is typed in a card while new cards are being made", async () => {
    vi.mocked(api.generateCards).mockResolvedValue({ saved: 1, skipped: 0, documentNames: ["bio.pdf"] });
    await list([card("a")], "/study?docs=bio");
    click(screen.getByRole("button", { name: "Edit", hidden: true }));
    fireEvent.change(screen.getByLabelText("Question (front)"), { target: { value: "Half typed" } });
    click(button("Make flashcards"));
    await screen.findByText(/1 flashcard made/);

    await waitFor(() => expect(api.getCards).toHaveBeenCalledTimes(2));
    expect((screen.getByLabelText("Question (front)") as HTMLTextAreaElement).value).toBe("Half typed");
  });

  it("finds and sorts cards, and says when each comes back", async () => {
    await list([
      card("a", { topic: "Roots", dueOn: "2026-12-28" }), card("b", { topic: "Cells", dueOn: "2026-12-24", answer: "Osmosis moves water." }),
      card("c", { topic: "", dueOn: "2026-12-26" }),
    ]);
    const order = () => [...document.querySelectorAll(".study-item-question")].map((e) => e.textContent?.slice(-2, -1)).join("");
    const sort = (value: string) => fireEvent.change(screen.getByLabelText("Sort cards"), { target: { value } });
    expect(screen.getByText("Due now")).toBeTruthy();
    expect(screen.getAllByText(/^Next review /)).toHaveLength(2);
    expect(order()).toBe("abc");
    sort("due");
    expect(order()).toBe("bca");
    sort("topic");
    expect(order()).toBe("bac");

    fireEvent.change(screen.getByLabelText("Search your cards"), { target: { value: "water OSMOSIS" } });
    expect(order()).toBe("b");
    expect(screen.getByText("1 of 3 cards")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Search your cards"), { target: { value: "nothing" } });
    click(button("Clear the search"));
    expect(order()).toBe("bac");
  });

  it("loads the list again after a failure", async () => {
    vi.mocked(api.getCards).mockRejectedValueOnce(new Error("down")).mockResolvedValue([card("a")]);
    open([]);
    tab(/All cards/);
    await screen.findByRole("alert");
    click(button("Try again"));

    expect(await screen.findByText("1 card")).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("deletes only after a yes", async () => {
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
    vi.mocked(api.deleteCard).mockResolvedValue();
    await list([card("a"), card("b")]);
    click(screen.getAllByRole("button", { name: "Delete", hidden: true })[0]);
    expect(api.deleteCard).not.toHaveBeenCalled();

    confirm.mockReturnValue(true);
    click(screen.getAllByRole("button", { name: "Delete", hidden: true })[0]);
    await screen.findByText("1 card");
    expect(api.deleteCard).toHaveBeenCalledWith("a");
  });
});
