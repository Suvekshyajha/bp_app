import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import * as api from "../api";
import { JOURNAL_DRAFT_KEY } from "../services/journalDraft";
import { addDays } from "../services/journalStats";
import { localDate } from "../services/journalText";
import { JournalPage } from "./JournalPage";

vi.mock("../api", async (original) => ({
  ...(await original<typeof import("../api")>()),
  getJournal: vi.fn(),
  getJournalDays: vi.fn(),
  getJournalEntry: vi.fn(),
  saveJournalEntry: vi.fn(),
  deleteJournalEntry: vi.fn(),
  summarizeJournal: vi.fn(),
}));

const TODAY = localDate(new Date());
const row = { id: "e1", title: "Proposal", entryDate: "2026-11-20", preview: "Finished it.", mood: 4, tags: ["work"] };
const none = { items: [], total: 0, matched: 0 };
const one = { items: [row], total: 1, matched: 1 };

function open() {
  render(
    <MemoryRouter initialEntries={["/journal"]}>
      <JournalPage displayName="Asha" onLogout={vi.fn()} />
    </MemoryRouter>,
  );
}

const body = () => screen.getByLabelText("Entry text") as HTMLDivElement;
const write = (text: string) => {
  body().textContent = text;
  fireEvent.input(body());
};
const tagBox = () => screen.getByLabelText("Add a tag") as HTMLInputElement;
const addTag = (text: string, key = "Enter") => {
  fireEvent.change(tagBox(), { target: { value: text } });
  fireEvent.keyDown(tagBox(), { key });
};
const editorMood = (name: string) => within(screen.getByRole("radiogroup", { name: "Mood" })).getByRole("radio", { name });

beforeEach(() => {
  window.localStorage.clear();
  window.localStorage.setItem(
    "day2.identity",
    JSON.stringify({ userId: "user-1", displayName: "Asha", email: "a@example.com" }),
  );
  vi.mocked(api.getJournal).mockResolvedValue(none);
  vi.mocked(api.getJournalDays).mockResolvedValue([]);
  vi.mocked(api.saveJournalEntry).mockImplementation(async (id, entry) => ({ id, ...entry }));
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.resetAllMocks();
});

describe("JournalPage: mood and tags", () => {
  it("saves the chosen mood and tags with the entry", async () => {
    open();
    await screen.findByText(/write your first entry/i);

    write("A good day");
    fireEvent.click(editorMood("Good"));
    addTag("Work");
    addTag("#Home", ",");
    fireEvent.click(screen.getByRole("button", { name: /save entry/i }));

    await screen.findByText("Saved");
    expect(vi.mocked(api.saveJournalEntry).mock.calls[0][1]).toMatchObject({ mood: 4, tags: ["work", "home"] });
  });

  it("clears the mood when the same face is pressed again", async () => {
    open();
    await screen.findByText(/write your first entry/i);

    write("x");
    fireEvent.click(editorMood("Good"));
    expect(editorMood("Good").getAttribute("aria-checked")).toBe("true");
    fireEvent.click(editorMood("Good"));
    expect(editorMood("Good").getAttribute("aria-checked")).toBe("false");
    fireEvent.click(screen.getByRole("button", { name: /save entry/i }));

    await screen.findByText("Saved");
    expect(vi.mocked(api.saveJournalEntry).mock.calls[0][1]).toMatchObject({ mood: 0, tags: [] });
  });

  it("tidies tags, ignores repeats, removes with × or Backspace, and stops at five", async () => {
    open();
    await screen.findByText(/write your first entry/i);

    addTag("  Work   Trip ");
    addTag("work trip");
    expect(screen.getAllByText(/#work trip/)).toHaveLength(1);

    fireEvent.click(screen.getByRole("button", { name: "Remove tag work trip" }));
    expect(screen.queryByText(/#work trip/)).toBeNull();

    addTag("a");
    addTag("b");
    fireEvent.keyDown(tagBox(), { key: "Backspace" });
    expect(screen.queryByText("#b")).toBeNull();
    expect(screen.getByText(/#a/)).toBeTruthy();

    for (const tag of ["b", "c", "d", "e"]) addTag(tag);
    expect(screen.queryByLabelText("Add a tag")).toBeNull();
  });

  it("shows the mood and tags of an entry that is opened", async () => {
    vi.mocked(api.getJournal).mockResolvedValue(one);
    vi.mocked(api.getJournalEntry).mockResolvedValue({
      id: "e1", title: "Proposal", content: "Finished it.", entryDate: "2026-11-20", mood: 4, tags: ["work"],
    });
    open();

    fireEvent.click(await screen.findByRole("button", { name: /Proposal/ }));

    await waitFor(() => expect(editorMood("Good").getAttribute("aria-checked")).toBe("true"));
    expect(screen.getAllByText("#work").length).toBeGreaterThan(0);
  });

  it("restores the mood and tags of an earlier draft", async () => {
    window.localStorage.setItem(
      JOURNAL_DRAFT_KEY,
      JSON.stringify({
        userId: "user-1", id: "d1", title: "Left open", content: "Half", entryDate: "2026-11-21",
        stored: false, mood: 2, tags: ["rest"], savedAt: Date.now(),
      }),
    );
    open();

    fireEvent.click(await screen.findByRole("button", { name: "Restore" }));

    expect(editorMood("Low").getAttribute("aria-checked")).toBe("true");
    expect(screen.getByText("#rest")).toBeTruthy();
  });

  it("filters the list by mood and by tag", async () => {
    vi.mocked(api.getJournal).mockResolvedValue(one);
    open();
    await screen.findByRole("button", { name: /Proposal/ });

    fireEvent.click(within(screen.getByRole("group", { name: "Filter by mood" })).getByRole("button", { name: "Great" }));
    await waitFor(() => expect(vi.mocked(api.getJournal).mock.calls.at(-1)?.[0]).toMatchObject({ mood: 5 }));

    fireEvent.click(within(screen.getByRole("group", { name: "Filter by tag" })).getByRole("button", { name: "#work" }));
    await waitFor(() => expect(vi.mocked(api.getJournal).mock.calls.at(-1)?.[0]).toMatchObject({ mood: 5, tag: "work" }));

    fireEvent.click(within(screen.getByRole("group", { name: "Filter by mood" })).getByRole("button", { name: "Great" }));
    await waitFor(() => expect(vi.mocked(api.getJournal).mock.calls.at(-1)?.[0]).not.toHaveProperty("mood"));
  });
});

describe("JournalPage: the month", () => {
  it("puts a dot on days with entries, with their count and mood", async () => {
    vi.mocked(api.getJournalDays).mockResolvedValue([{ date: TODAY, count: 2, mood: 4 }]);
    open();

    const day = await screen.findByRole("button", { name: /2 entries, mood good/ });

    expect(day.querySelector(".cal-dot")).not.toBeNull();
    expect(day.className).toContain("mood-4");
    expect((day as HTMLButtonElement).disabled).toBe(false);
  });

  it("has nothing to press on a day without entries", async () => {
    vi.mocked(api.getJournalDays).mockResolvedValue([{ date: TODAY, count: 1, mood: null }]);
    open();
    await screen.findByRole("button", { name: /1 entry/ });

    const calendar = screen.getByRole("group", { name: /^Calendar/ });
    const empty = within(calendar).getAllByRole("button").filter((b) => (b as HTMLButtonElement).disabled);

    expect(empty.length).toBeGreaterThan(20);
  });

  it("shows only that day's entries when a day is chosen, and shows all again", async () => {
    vi.mocked(api.getJournalDays).mockResolvedValue([{ date: TODAY, count: 1, mood: null }]);
    open();

    fireEvent.click(await screen.findByRole("button", { name: /1 entry/ }));

    await waitFor(() =>
      expect(vi.mocked(api.getJournal).mock.calls.at(-1)?.[0]).toMatchObject({ from: TODAY, to: TODAY }),
    );
    fireEvent.click(await screen.findByRole("button", { name: "Show all" }));
    await waitFor(() => expect(vi.mocked(api.getJournal).mock.calls.at(-1)?.[0]).not.toHaveProperty("from"));
  });

  it("speaks gently about days in a row", async () => {
    vi.mocked(api.getJournalDays).mockResolvedValue([
      { date: TODAY, count: 1, mood: null },
      { date: addDays(TODAY, -1), count: 1, mood: null },
      { date: addDays(TODAY, -2), count: 1, mood: null },
    ]);
    open();

    expect(await screen.findByText(/3 days in a row\. Lovely\. Skipping a day is always fine/)).toBeTruthy();
    expect(screen.getByText(/Longest run so far: 3 days/)).toBeTruthy();
  });

  it("does not scold when nothing was written", async () => {
    open();

    expect(await screen.findByText(/no schedule/i)).toBeTruthy();
    expect(await screen.findByText("Nothing written this month yet.")).toBeTruthy();
  });

  it("charts how the month felt, and says what to do when no mood was given", async () => {
    vi.mocked(api.getJournalDays).mockResolvedValue([
      { date: TODAY, count: 1, mood: 4 }, { date: addDays(TODAY, -1), count: 1, mood: 2 },
    ]);
    open();

    const chart = await screen.findByRole("list", { name: /Mood on each day/ });

    expect(within(chart).getAllByRole("listitem").length).toBeGreaterThan(0);
    expect(screen.getByText(/Average: (Okay|Good) \(/)).toBeTruthy();
  });

  it("draws a day between two moods at its own height, in the colour the calendar gives it", async () => {
    vi.mocked(api.getJournalDays).mockResolvedValue([{ date: TODAY, count: 2, mood: 3.5 }]);
    open();

    const bar = within(await screen.findByRole("listitem", { name: /Good, 3.5 of 5 on average/ }));

    expect(bar.queryByText("Okay")).toBeNull();
    const drawn = document.querySelector<HTMLElement>(".mood-bar")!;
    expect(drawn.style.height).toBe("70%");
    expect(drawn.className).toContain("mood-4");
    expect(screen.getByRole("button", { name: /2 entries, mood good/ }).className).toContain("mood-4");
    expect(screen.getByText(/several entries shows their average/)).toBeTruthy();
  });

  it("keeps the chart in place while the month is read again after a save", async () => {
    vi.mocked(api.getJournalDays).mockResolvedValue([{ date: TODAY, count: 1, mood: 2 }]);
    open();
    await screen.findByText("How you felt");
    vi.mocked(api.getJournalDays).mockReturnValue(new Promise(() => {}));

    write("Another");
    fireEvent.click(screen.getByRole("button", { name: /save entry/i }));
    await screen.findByText("Saved");

    expect(screen.getByText("How you felt")).toBeTruthy();
  });

  it("says why a mood alone cannot be saved", async () => {
    open();
    await screen.findByText(/write your first entry/i);
    fireEvent.click(editorMood("Good"));

    expect(screen.getByText("Write a few words to save your mood")).toBeTruthy();
  });

  it("leaves the mood chart out when no entry has a mood", async () => {
    vi.mocked(api.getJournalDays).mockResolvedValue([{ date: TODAY, count: 1, mood: null }]);
    open();
    await screen.findByRole("button", { name: /1 entry/ });

    expect(screen.queryByText("How you felt")).toBeNull();
    expect(screen.queryByText(/Add a mood/)).toBeNull();
  });

  it("moves to the previous month and asks for its days", async () => {
    open();
    await screen.findByText("Nothing written this month yet.");
    vi.mocked(api.getJournalDays).mockClear();

    fireEvent.click(screen.getByRole("button", { name: "Previous month" }));

    await waitFor(() => expect(vi.mocked(api.getJournalDays)).toHaveBeenCalled());
    const [from, to] = vi.mocked(api.getJournalDays).mock.calls[0];
    expect(from.endsWith("-01")).toBe(true);
    expect(from < TODAY.slice(0, 8) + "01" && to < TODAY.slice(0, 8) + "01").toBe(true);
    expect(await screen.findByRole("button", { name: "Today" })).toBeTruthy();
  });

  it("says so, quietly, when the month cannot be loaded", async () => {
    vi.mocked(api.getJournalDays).mockRejectedValue(new Error("HTTP 503"));
    open();

    expect(await screen.findByText("Could not load this month.")).toBeTruthy();
  });
});
