import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import * as api from "../api";
import { JOURNAL_DRAFT_KEY } from "../services/journalDraft";
import { JournalPage } from "./JournalPage";

vi.mock("../api", async (original) => ({
  ...(await original<typeof import("../api")>()),
  getJournal: vi.fn(),
  getJournalEntry: vi.fn(),
  saveJournalEntry: vi.fn(),
  deleteJournalEntry: vi.fn(),
  summarizeJournal: vi.fn(),
}));

const row = { id: "e1", title: "Proposal", entryDate: "2026-11-20", preview: "Finished it." };
const full = { id: "e1", title: "Proposal", content: "Finished **it**.", entryDate: "2026-11-20" };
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

beforeEach(() => {
  window.localStorage.clear();
  window.localStorage.setItem(
    "day2.identity",
    JSON.stringify({ userId: "user-1", displayName: "Asha", email: "a@example.com" }),
  );
  vi.mocked(api.getJournal).mockResolvedValue(none);
  vi.mocked(api.saveJournalEntry).mockImplementation(async (id, entry) => ({ id, ...entry }));
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.resetAllMocks();
});

describe("JournalPage: unsaved writing is kept on this device", () => {
  it("keeps a draft a moment after the last change", async () => {
    open();
    await screen.findByText(/write your first entry/i);

    write("Do not lose me");

    await waitFor(() => expect(window.localStorage.getItem(JOURNAL_DRAFT_KEY)).not.toBeNull(), { timeout: 4000 });
    expect(JSON.parse(window.localStorage.getItem(JOURNAL_DRAFT_KEY) as string).content).toBe("Do not lose me");
    expect(await screen.findByText(/draft kept on this device/i)).toBeTruthy();
  });

  it("removes the draft once the entry is saved", async () => {
    open();
    await screen.findByText(/write your first entry/i);
    write("Saved soon");
    await waitFor(() => expect(window.localStorage.getItem(JOURNAL_DRAFT_KEY)).not.toBeNull(), { timeout: 4000 });

    fireEvent.click(screen.getByRole("button", { name: /save entry/i }));

    await screen.findByText("Saved");
    expect(window.localStorage.getItem(JOURNAL_DRAFT_KEY)).toBeNull();
  });

  it("offers an earlier draft and restores it", async () => {
    window.localStorage.setItem(
      JOURNAL_DRAFT_KEY,
      JSON.stringify({
        userId: "user-1", id: "d1", title: "Left open", content: "Half a thought",
        entryDate: "2026-11-21", stored: false, savedAt: Date.now(),
      }),
    );
    open();

    expect(await screen.findByText(/unsaved entry from/i)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Restore" }));

    expect((screen.getByLabelText("Entry title") as HTMLInputElement).value).toBe("Left open");
    expect(body().textContent).toBe("Half a thought");
    expect(screen.queryByText(/unsaved entry from/i)).toBeNull();
  });

  it("forgets an earlier draft when the user discards it", async () => {
    window.localStorage.setItem(
      JOURNAL_DRAFT_KEY,
      JSON.stringify({
        userId: "user-1", id: "d1", title: "Old", content: "x",
        entryDate: "2026-11-21", stored: false, savedAt: Date.now(),
      }),
    );
    open();

    fireEvent.click(await screen.findByRole("button", { name: "Discard" }));

    expect(window.localStorage.getItem(JOURNAL_DRAFT_KEY)).toBeNull();
    expect(screen.queryByText(/unsaved entry from/i)).toBeNull();
  });

  it("does not write over an earlier draft that has not been answered", async () => {
    const earlier = {
      userId: "user-1", id: "d1", title: "Old", content: "keep me",
      entryDate: "2026-11-21", stored: false, savedAt: 1,
    };
    window.localStorage.setItem(JOURNAL_DRAFT_KEY, JSON.stringify(earlier));
    open();
    await screen.findByText(/unsaved entry from/i);

    write("brand new words");
    await new Promise((resolve) => setTimeout(resolve, 1800));

    expect(JSON.parse(window.localStorage.getItem(JOURNAL_DRAFT_KEY) as string).content).toBe("keep me");
  });
});

describe("JournalPage: summaries stay on this page", () => {
  const summary = {
    text: "You finished the **proposal** [J1].",
    used: [{ id: "e1", title: "Proposal", entryDate: "2026-11-20" }],
    matched: 1,
  };

  it("summarizes the open entry in a panel, without leaving the page", async () => {
    vi.mocked(api.getJournal).mockResolvedValue(one);
    vi.mocked(api.getJournalEntry).mockResolvedValue(full);
    vi.mocked(api.summarizeJournal).mockResolvedValue(summary);
    open();

    fireEvent.click(await screen.findByRole("button", { name: /Proposal/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Summarize this entry" }));

    expect(await screen.findByText(/Writing the summary/)).toBeTruthy();
    const panel = await screen.findByRole("region", { name: /Summary: “Proposal”/ });
    await waitFor(() => expect(panel.textContent).toContain("You finished the proposal [J1]."));
    expect(vi.mocked(api.summarizeJournal)).toHaveBeenCalledWith({ entryId: "e1" });
    expect(panel.textContent).toContain("J1 · ");
  });

  it("summarizes this week by its dates", async () => {
    vi.mocked(api.getJournal).mockResolvedValue(one);
    vi.mocked(api.summarizeJournal).mockResolvedValue(summary);
    open();

    fireEvent.click(await screen.findByRole("button", { name: "Summarize this week" }));

    await screen.findByRole("region", { name: /Summary: This week/ });
    expect(vi.mocked(api.summarizeJournal).mock.calls[0][0]).toMatchObject({
      from: expect.stringMatching(/^\d{4}-\d{2}-\d{2}$/),
      to: expect.stringMatching(/^\d{4}-\d{2}-\d{2}$/),
    });
  });

  it("summarizes a search by its topic", async () => {
    vi.mocked(api.getJournal).mockResolvedValue(one);
    vi.mocked(api.summarizeJournal).mockResolvedValue(summary);
    open();

    fireEvent.change(await screen.findByLabelText("Search entries by keyword"), { target: { value: "trip" } });
    fireEvent.click(await screen.findByRole("button", { name: "About “trip”" }));

    await screen.findByRole("region", { name: /Summary: About “trip”/ });
    expect(vi.mocked(api.summarizeJournal)).toHaveBeenCalledWith({ topic: "trip" });
  });

  it("says so when there was nothing to summarize", async () => {
    vi.mocked(api.getJournal).mockResolvedValue(one);
    vi.mocked(api.summarizeJournal).mockResolvedValue({ text: "", used: [], matched: 0 });
    open();

    fireEvent.click(await screen.findByRole("button", { name: "Summarize this month" }));

    expect(await screen.findByText("No entries to summarize.")).toBeTruthy();
  });

  it("shows the server's reason when the summary fails, and can be closed", async () => {
    vi.mocked(api.getJournal).mockResolvedValue(one);
    vi.mocked(api.summarizeJournal).mockRejectedValue(new Error("Too many journal summaries. Try again in 20 seconds."));
    open();

    fireEvent.click(await screen.findByRole("button", { name: "Summarize this month" }));

    expect((await screen.findByRole("alert")).textContent).toContain("Too many journal summaries");
    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("region", { name: /Summary/ })).toBeNull();
  });

  it("opens an entry the summary was read from", async () => {
    vi.mocked(api.getJournal).mockResolvedValue(one);
    vi.mocked(api.getJournalEntry).mockResolvedValue(full);
    vi.mocked(api.summarizeJournal).mockResolvedValue(summary);
    open();

    fireEvent.click(await screen.findByRole("button", { name: "Summarize this month" }));
    const list = await screen.findByRole("list", { name: "Entries read" });
    fireEvent.click(list.querySelector("button") as HTMLElement);

    await waitFor(() => expect((screen.getByLabelText("Entry title") as HTMLInputElement).value).toBe("Proposal"));
  });

  it("offers nothing to summarize in an empty journal", async () => {
    open();
    await screen.findByText(/write your first entry/i);

    expect((screen.getByRole("button", { name: "Summarize this week" }) as HTMLButtonElement).disabled).toBe(true);
  });
});

describe("JournalPage: download the journal", () => {
  const readBlob = (blob: Blob) =>
    new Promise<string>((resolve) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result));
      reader.readAsText(blob);
    });

  it("downloads every entry as a Markdown file", async () => {
    vi.mocked(api.getJournal).mockResolvedValue(one);
    vi.mocked(api.getJournalEntry).mockResolvedValue(full);
    const made: Blob[] = [];
    URL.createObjectURL = vi.fn((blob: Blob) => (made.push(blob), "blob:journal"));
    URL.revokeObjectURL = vi.fn();
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
    open();
    await screen.findByRole("button", { name: /Proposal/ });

    fireEvent.click(screen.getByRole("button", { name: "Markdown" }));

    await waitFor(() => expect(click).toHaveBeenCalled());
    const text = await readBlob(made[0]);
    expect(text).toContain("## Proposal");
    expect(text).toContain("Finished **it**.");
    expect(text).toContain("(2026-11-20)");
  });

  it("says so when the export does not finish", async () => {
    vi.mocked(api.getJournal).mockResolvedValue(one);
    vi.mocked(api.getJournalEntry).mockRejectedValue(new Error("HTTP 500"));
    vi.useFakeTimers({ shouldAdvanceTime: true });
    open();
    await screen.findByRole("button", { name: /Proposal/ });

    fireEvent.click(screen.getByRole("button", { name: "Markdown" }));
    await vi.advanceTimersByTimeAsync(30_000);

    expect((await screen.findByRole("alert")).textContent).toContain("export did not finish");
    vi.useRealTimers();
  });
});

describe("JournalPage: leaving with the Back button", () => {
  it("keeps writing typed just before the page is left", async () => {
    open();
    await screen.findByText(/write your first entry/i);
    write("Typed a moment ago");

    cleanup(); // the page unmounts, as on Back, before the autosave delay passes

    expect(JSON.parse(window.localStorage.getItem(JOURNAL_DRAFT_KEY) as string).content).toBe("Typed a moment ago");
  });
});

describe("JournalPage: reaching entries and tags", () => {
  const many = { items: [{ ...row, tags: ["work"] }], total: 8, matched: 8 };

  it("goes back to the recent entries after View all", async () => {
    vi.mocked(api.getJournal).mockResolvedValue(many);
    open();
    fireEvent.click(await screen.findByRole("button", { name: "View all entries" }));

    fireEvent.click(await screen.findByRole("button", { name: "Show fewer" }));

    expect(screen.queryByRole("button", { name: "Show fewer" })).toBeNull();
  });

  it("can offer the tags of older entries", async () => {
    vi.mocked(api.getJournal).mockImplementation(async (options) =>
      options.limit === 1000 ? { ...many, items: [...many.items, { ...row, id: "e2", tags: ["family"] }] } : many);
    open();

    fireEvent.click(await screen.findByRole("button", { name: "All tags" }));

    expect(await screen.findByRole("button", { name: "#family" })).toBeTruthy();
  });
});
