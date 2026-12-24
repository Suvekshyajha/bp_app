import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "../api";
import type { DocumentInfo, StudyCard } from "../types";
import { StudyPage } from "./StudyPage";

vi.mock("../api", async (original) => ({
  ...(await original<typeof import("../api")>()),
  getDueCards: vi.fn(),
  getStudyCounts: vi.fn(),
  reviewCard: vi.fn(),
  generateCards: vi.fn(),
  getDocuments: vi.fn(),
}));
vi.mock("../services/localDay", () => ({ localToday: () => "2026-12-24" }));

afterEach(() => {
  cleanup();
  vi.resetAllMocks();
});

const click = (element: HTMLElement) => fireEvent.click(element);
const setCount = (value: string) => fireEvent.change(screen.getByLabelText(/How many questions/i), { target: { value } });

const COUNTS = { total: 2, due: 2, new: 2, reviewedToday: 0 };

function card(id: string, extra: Partial<StudyCard> = {}): StudyCard {
  return {
    id, documentId: "d1", sourceName: "Biology.pdf", chunkIndex: 0, page: 3,
    passage: "Photosynthesis makes sugar.", question: "What does photosynthesis make? (" + id + ")", answer: "Sugar.", topic: "", origin: "notes",
    dueOn: "2026-12-24", reps: 0, ...extra,
  };
}

function doc(id: string, status: DocumentInfo["status"] = "ready"): DocumentInfo {
  return { id, filename: id + ".pdf", status, createdAt: "2026-11-01T10:00:00Z" };
}

function open(cards: StudyCard[], documents: DocumentInfo[] = [doc("notes")]) {
  vi.mocked(api.getDueCards).mockResolvedValue({ cards, counts: { ...COUNTS, due: cards.length } });
  vi.mocked(api.getDocuments).mockResolvedValue(documents);
  render(
    <MemoryRouter>
      <StudyPage displayName="Asha" onLogout={vi.fn()} />
    </MemoryRouter>,
  );
  fireEvent.click(screen.getByRole("tab", { name: /Review/ }));
}

describe("the Study page", () => {
  it("shows the question first and keeps the answer, passage and source hidden", async () => {
    open([card("a")]);
    await screen.findByText(/What does photosynthesis make/);

    expect(screen.queryByText("Sugar.")).toBeNull();
    expect(screen.queryByText(/Photosynthesis makes sugar/)).toBeNull();
    expect(screen.getByRole("button", { name: "Show answer" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /^Good/ })).toBeNull();
  });

  it("shows the answer, its passage, the file name and the page after Show answer", async () => {
    open([card("a")]);
    click(await screen.findByRole("button", { name: "Show answer" }));

    expect(screen.getByText("Sugar.")).toBeTruthy();
    expect(screen.getByText(/Photosynthesis makes sugar/)).toBeTruthy();
    expect(screen.getByText(/Biology\.pdf/)).toBeTruthy();
    expect(screen.getByText(/page 3/i)).toBeTruthy();
    for (const name of [/^Again/, /^Good/, /^Easy/]) expect(screen.getByRole("button", { name })).toBeTruthy();
  });

  it("leaves the page out of the source line when the card has none", async () => {
    open([card("a", { page: null })]);
    click(await screen.findByRole("button", { name: "Show answer" }));

    expect(screen.queryByText(/page/i)).toBeNull();
    expect(screen.getByText(/Biology\.pdf/)).toBeTruthy();
  });

  it("grades with a button and moves to the next card", async () => {
    vi.mocked(api.reviewCard).mockResolvedValue(card("a"));
    open([card("a"), card("b")]);
    click(await screen.findByRole("button", { name: "Show answer" }));
    click(screen.getByRole("button", { name: /^Good/ }));

    expect(api.reviewCard).toHaveBeenCalledWith("a", "good", "2026-12-24");
    expect(await screen.findByText(/\(b\)/)).toBeTruthy();
  });

  it("works from the keyboard: space shows the answer, 1 2 3 grade", async () => {
    vi.mocked(api.reviewCard).mockResolvedValue(card("a"));
    open([card("a"), card("b")]);
    await screen.findByText(/\(a\)/);

    fireEvent.keyDown(window, { key: " " });
    await screen.findByText("Sugar.");
    fireEvent.keyDown(window, { key: "3" });

    await waitFor(() => expect(api.reviewCard).toHaveBeenCalledWith("a", "easy", "2026-12-24"));
  });

  it("adds its key listener once, so no key press can land on a stale one", async () => {
    // A listener that is taken off and put back after every render leaves a gap in which the screen already shows
    // the new card but the attached listener still believes there is none: a quick key press is ignored (this
    // failed now and then on a slow CI runner). One listener that reads the newest state has no such gap.
    const add = vi.spyOn(window, "addEventListener");
    const keydowns = () => add.mock.calls.filter(([type]) => type === "keydown").length;
    vi.mocked(api.reviewCard).mockResolvedValue(card("a"));
    open([card("a"), card("b")]);
    await screen.findByText(/\(a\)/);
    const first = keydowns();

    click(screen.getByRole("button", { name: "Show answer" }));
    click(screen.getByRole("button", { name: /^Good/ }));
    await screen.findByText(/\(b\)/);

    expect(first).toBeGreaterThan(0);
    expect(keydowns()).toBe(first);
  });

  it("does not take the keys while typing in a field", async () => {
    open([card("a")]);
    await screen.findByText(/\(a\)/);
    const count = screen.getByLabelText(/How many questions/i);

    fireEvent.keyDown(count, { key: " " });

    expect(screen.queryByText("Sugar.")).toBeNull();
  });

  it("shows the error and keeps the card when a review fails", async () => {
    vi.mocked(api.reviewCard).mockRejectedValue(new Error("Study cards are unavailable. Please try again."));
    open([card("a")]);
    click(await screen.findByRole("button", { name: "Show answer" }));
    click(screen.getByRole("button", { name: /^Good/ }));

    expect((await screen.findByRole("alert")).textContent).toMatch(/unavailable/i);
    expect(screen.getByText("Sugar.")).toBeTruthy();
  });

  it("says nothing is due and offers the generate panel when there are no cards", async () => {
    open([]);

    expect(await screen.findByText(/Nothing due/i)).toBeTruthy();
    expect(screen.getByRole("button", { name: /Make questions/i })).toBeTruthy();
  });
});

describe("making questions", () => {
  it("lists only ready documents", async () => {
    open([], [doc("notes"), doc("busy", "processing"), doc("broken", "failed")]);
    await screen.findByText(/Nothing due/i);

    const options = within(screen.getByLabelText("Document")).getAllByRole("option").map((o) => o.textContent);
    expect(options).toEqual(["notes.pdf"]);
  });

  it("sends the document, the count and the day, disables the button while it runs, then shows saved and skipped", async () => {
    let finish: (r: { saved: number; skipped: number; documentNames: string[] }) => void = () => undefined;
    vi.mocked(api.generateCards).mockReturnValue(new Promise((resolve) => (finish = resolve)));
    open([]);
    await screen.findByText(/Nothing due/i);

    setCount("6");
    click(screen.getByRole("button", { name: /Make questions/i }));

    expect(api.generateCards).toHaveBeenCalledWith(["notes"], 6, "2026-12-24");
    expect((screen.getByRole("button", { name: /Making/i }) as HTMLButtonElement).disabled).toBe(true);

    vi.mocked(api.getDueCards).mockResolvedValue({ cards: [card("n")], counts: COUNTS });
    finish({ saved: 4, skipped: 2, documentNames: ["notes.pdf"] });

    expect(await screen.findByText(/4 new questions/i)).toBeTruthy();
    expect(screen.getByText(/2 skipped/i)).toBeTruthy();
    expect(await screen.findByText(/\(n\)/)).toBeTruthy();
  });

  it("shows the plain error from a refused run and lets the user try again", async () => {
    vi.mocked(api.generateCards).mockRejectedValue(new Error("Could not make questions from this document."));
    open([]);
    click(await screen.findByRole("button", { name: /Make questions/i }));

    expect((await screen.findByRole("alert")).textContent).toBe("Could not make questions from this document.");
    expect((screen.getByRole("button", { name: /Make questions/i }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("keeps the count between 1 and 20", async () => {
    vi.mocked(api.generateCards).mockResolvedValue({ saved: 1, skipped: 0, documentNames: ["notes.pdf"] });
    open([]);
    await screen.findByText(/Nothing due/i);

    setCount("500");
    click(screen.getByRole("button", { name: /Make questions/i }));

    expect(api.generateCards).toHaveBeenCalledWith(["notes"], 20, "2026-12-24");
  });

  it("explains when there is no ready document", async () => {
    open([], []);

    expect(await screen.findByText(/Upload a document in the Library/i)).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Make questions/i })).toBeNull();
  });
});
