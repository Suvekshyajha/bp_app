import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "../api";
import type { DocumentInfo, StudyAnswer } from "../types";
import { StudyPage } from "./StudyPage";

vi.mock("../api", async (original) => ({
  ...(await original<typeof import("../api")>()),
  getDueCards: vi.fn(),
  getDocuments: vi.fn(),
  uploadDocument: vi.fn(),
  askNotes: vi.fn(),
  createCard: vi.fn(),
}));
vi.mock("../services/localDay", () => ({ localToday: () => "2026-12-24" }));

afterEach(() => {
  cleanup();
  vi.resetAllMocks();
});

const doc = (id: string, status = "ready") =>
  ({ id, filename: id + ".pdf", status, createdAt: "2026-12-01T10:00:00Z" }) as DocumentInfo;

const FROM_NOTES: StudyAnswer = {
  covered: true, answer: "### Osmosis\n\nWater moves [C1].",
  sources: [{ id: "p1", payload: { document_id: "bio", filename: "bio.pdf", content: "Water moves.", page: 2 } }],
  extra: "", extraKind: "", extraSources: [],
};
const NOT_COVERED: StudyAnswer = { ...FROM_NOTES, covered: false, answer: "", sources: [] };

async function open(documents = [doc("bio"), doc("chem")], address = "/study?docs=bio") {
  vi.mocked(api.getDueCards).mockResolvedValue({ cards: [], counts: { total: 0, due: 0, new: 0, reviewedToday: 0 } });
  vi.mocked(api.getDocuments).mockResolvedValue(documents);
  render(
    <MemoryRouter initialEntries={[address]}>
      <StudyPage displayName="Asha" onLogout={vi.fn()} />
    </MemoryRouter>,
  );
  if (documents.length) await screen.findByRole("checkbox", { name: /bio\.pdf/ });
}

const box = () => screen.getByLabelText("Your question") as HTMLTextAreaElement;
const button = (name: string | RegExp) => screen.getByRole("button", { name }) as HTMLButtonElement;
const type = (text: string) => fireEvent.change(box(), { target: { value: text } });
const ask = (text: string) => {
  type(text);
  fireEvent.keyDown(box(), { key: "Enter" });
};

describe("choosing sources", () => {
  it("ticks several documents and sends them all with the question", async () => {
    vi.mocked(api.askNotes).mockResolvedValue(FROM_NOTES);
    await open();
    fireEvent.click(screen.getByRole("checkbox", { name: /chem\.pdf/ }));
    ask("What is osmosis?");

    await waitFor(() => expect(api.askNotes).toHaveBeenCalledWith({
      question: "What is osmosis?", documentIds: ["bio", "chem"], extra: "", earlier: [],
    }));
    await screen.findByRole("heading", { name: "Osmosis" });
  });

  it("cannot ask with nothing chosen, and says why", async () => {
    await open([doc("bio")], "/study");
    ask("What is osmosis?");

    expect(button("Ask").disabled).toBe(true);
    expect(screen.getByText(/Tick at least one document to ask/)).toBeTruthy();
    expect(api.askNotes).not.toHaveBeenCalled();
  });

  it("does not let a document that is not ready be ticked", async () => {
    await open([doc("bio"), doc("busy", "processing"), doc("bad", "failed")]);

    expect((screen.getByRole("checkbox", { name: /busy/ }) as HTMLInputElement).disabled).toBe(true);
    expect((screen.getByRole("checkbox", { name: /bad\.pdf\s*Could not be read/ }) as HTMLInputElement).disabled).toBe(true);
  });

  it("uploads a file from here and ticks it", async () => {
    vi.mocked(api.uploadDocument).mockResolvedValue(doc("new"));
    await open();
    fireEvent.change(screen.getByLabelText("Upload a file to study"), { target: { files: [new File(["x"], "new.pdf")] } });

    await waitFor(() => expect((screen.getByRole("checkbox", { name: /new\.pdf/ }) as HTMLInputElement).checked).toBe(true));
  });
});

describe("asking", () => {
  it("shows a formatted answer whose label opens the source, and empties the box", async () => {
    vi.mocked(api.askNotes).mockResolvedValue(FROM_NOTES);
    await open();
    ask("What is osmosis?");

    expect(await screen.findByRole("heading", { level: 3, name: "Osmosis" })).toBeTruthy();
    expect(screen.getByText("From your notes")).toBeTruthy();
    expect(box().value).toBe("");
    fireEvent.click(document.querySelector(".citation-marker")!);
    expect((await screen.findAllByText(/bio\.pdf/)).length).toBeGreaterThan(1);
  });

  it("keeps Shift+Enter for a new line and sends only once while waiting", async () => {
    vi.mocked(api.askNotes).mockReturnValue(new Promise(() => undefined));
    await open();
    type("What is osmosis?");
    fireEvent.keyDown(box(), { key: "Enter", shiftKey: true });
    expect(api.askNotes).not.toHaveBeenCalled();

    fireEvent.keyDown(box(), { key: "Enter" });
    await screen.findByText(/Reading your notes/);
    ask("Another?");
    expect(api.askNotes).toHaveBeenCalledTimes(1);
  });

  it("starts on My notes, and asks for the web or the AI only when that is chosen", async () => {
    vi.mocked(api.askNotes).mockResolvedValue({
      ...FROM_NOTES, extra: "Roots do it.", extraKind: "web", extraSources: [{ id: "w", payload: { filename: "site.example", url: "https://site.example/a", source_kind: "web", section_title: "A page" } }],
    });
    await open();
    expect((screen.getByRole("radio", { name: "My notes" }) as HTMLInputElement).checked).toBe(true);
    fireEvent.click(screen.getByRole("radio", { name: "Notes + web" }));
    ask("What is osmosis?");

    const outside = await screen.findByRole("region", { name: "From the web, not from your notes" });
    expect(vi.mocked(api.askNotes).mock.calls[0][0].extra).toBe("web");
    expect(within(outside).getByText("Roots do it.")).toBeTruthy();
    expect(within(outside).queryByText(/Water moves/)).toBeNull();
  });

  it("says when the notes do not cover it and offers both ways out", async () => {
    vi.mocked(api.askNotes).mockResolvedValueOnce(NOT_COVERED).mockResolvedValueOnce({ ...NOT_COVERED, extra: "In general, yes.", extraKind: "ai" });
    await open();
    ask("Who won the cup?");
    await screen.findByText("Your notes don't cover this.");
    expect(button("Search the web")).toBeTruthy();
    fireEvent.click(button("Ask the AI"));

    const outside = await screen.findByRole("region", { name: "From the AI, not from your notes" });
    expect(within(outside).getByText("In general, yes.")).toBeTruthy();
    expect(vi.mocked(api.askNotes).mock.calls[1][0]).toEqual({
      question: "Who won the cup?", documentIds: ["bio"], extra: "ai", onlyExtra: true, earlier: [],
    });
  });

  it("sends the talk so far with a follow-up", async () => {
    vi.mocked(api.askNotes).mockResolvedValue(FROM_NOTES);
    await open();
    ask("What is osmosis?");
    await screen.findByText("From your notes");
    ask("Why does it happen?");

    await waitFor(() => expect(vi.mocked(api.askNotes).mock.calls[1]?.[0].earlier).toEqual([
      { question: "What is osmosis?", answer: FROM_NOTES.answer },
    ]));
    await waitFor(() => expect(screen.getAllByText("From your notes")).toHaveLength(2));
  });

  it("never sends web or AI text on to the next notes answer", async () => {
    vi.mocked(api.askNotes).mockResolvedValue({ ...NOT_COVERED, extra: "From the AI.", extraKind: "ai" });
    await open();
    ask("Who won the cup?");
    await screen.findByText("From the AI.");
    ask("Explain that more");

    await waitFor(() => expect(vi.mocked(api.askNotes).mock.calls[1]?.[0].earlier).toEqual([
      { question: "Who won the cup?", answer: "" },
    ]));
  });

  it("puts a failed question back in the box with the reason", async () => {
    vi.mocked(api.askNotes).mockRejectedValue(new Error("A document is still being prepared. Try again in a moment."));
    await open();
    ask("What is osmosis?");

    expect((await screen.findByRole("alert")).textContent).toMatch(/still being prepared/);
    expect(box().value).toBe("What is osmosis?");
  });

  it("shows the app's own message without offering to keep or explain it", async () => {
    vi.mocked(api.askNotes).mockResolvedValue({ ...FROM_NOTES, answer: "Are you safe right now?", sources: [] });
    await open();
    ask("Something");
    await screen.findByText("Are you safe right now?");

    expect(screen.queryByText("From your notes")).toBeNull();
    expect(within(screen.getByRole("article", { name: "Something" })).queryByRole("button")).toBeNull();
  });
});

describe("keeping an answer as a flashcard", () => {
  it("opens a filled form without labels, saves it once and says so", async () => {
    vi.mocked(api.askNotes).mockResolvedValue(FROM_NOTES);
    vi.mocked(api.createCard).mockResolvedValue(true);
    await open();
    ask("What is osmosis?");
    fireEvent.click(await screen.findByRole("button", { name: "Save as flashcard" }));

    expect((screen.getByLabelText("Answer (back)") as HTMLTextAreaElement).value).toBe("### Osmosis\n\nWater moves.");
    fireEvent.click(button("Save card"));
    fireEvent.submit(screen.getByRole("form", { name: "Save as flashcard" }));

    expect(await screen.findByText("Saved as a flashcard.")).toBeTruthy();
    expect(vi.mocked(api.createCard).mock.calls).toEqual([
      [{ question: "What is osmosis?", answer: "### Osmosis\n\nWater moves.", topic: "", origin: "own" }, "2026-12-24"],
    ]);
  });

  it("keeps the form and its text when another tab is opened, and when the card is already saved", async () => {
    vi.mocked(api.askNotes).mockResolvedValue(FROM_NOTES);
    vi.mocked(api.createCard).mockResolvedValue(false);
    await open();
    ask("What is osmosis?");
    fireEvent.click(await screen.findByRole("button", { name: "Save as flashcard" }));
    fireEvent.change(screen.getByLabelText("Topic (optional)"), { target: { value: "Water" } });
    fireEvent.click(screen.getByRole("tab", { name: /Review/ }));
    fireEvent.click(screen.getByRole("tab", { name: "Ask" }));
    fireEvent.click(button("Save card"));

    expect((await screen.findByRole("alert")).textContent).toMatch(/already have/);
    expect((screen.getByLabelText("Topic (optional)") as HTMLInputElement).value).toBe("Water");
  });

  it("marks a card from outside the notes with where it came from", async () => {
    vi.mocked(api.askNotes).mockResolvedValue({ ...NOT_COVERED, extra: "In general, yes.", extraKind: "ai" });
    vi.mocked(api.createCard).mockResolvedValue(true);
    await open();
    ask("Who?");
    fireEvent.click(await screen.findByRole("button", { name: "Save as flashcard" }));
    fireEvent.click(button("Save card"));

    await screen.findByText("Saved as a flashcard.");
    expect(vi.mocked(api.createCard).mock.calls[0][0].origin).toBe("ai");
  });

  it("keeps the text when saving fails, and refuses an answer that is too long", async () => {
    vi.mocked(api.askNotes).mockResolvedValue(FROM_NOTES);
    vi.mocked(api.createCard).mockRejectedValue(new Error("Your study cards are full."));
    await open();
    ask("What is osmosis?");
    fireEvent.click(await screen.findByRole("button", { name: "Save as flashcard" }));
    fireEvent.click(button("Save card"));
    expect((await screen.findByRole("alert")).textContent).toBe("Your study cards are full.");

    fireEvent.change(screen.getByLabelText("Answer (back)"), { target: { value: "a".repeat(1501) } });
    await waitFor(() => expect(button("Save card").disabled).toBe(false));
    fireEvent.click(button("Save card"));
    expect(screen.getByRole("alert").textContent).toMatch(/Shorten the answer/);
    expect(api.createCard).toHaveBeenCalledTimes(1);
  });
});
