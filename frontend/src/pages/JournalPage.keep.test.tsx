import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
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
}));

const row = { id: "e1", title: "Proposal", entryDate: "2026-11-20", preview: "Finished it." };
const full = { id: "e1", title: "Proposal", content: "Finished **it**.", entryDate: "2026-11-20" };
const none = { items: [], total: 0, matched: 0 };
const one = { items: [row], total: 1, matched: 1 };

function ChatProbe() {
  const state = useLocation().state as { newChat?: boolean; ask?: string } | null;
  return <p data-testid="chat">{state?.newChat ? "new chat: " : ""}{state?.ask}</p>;
}

function open() {
  render(
    <MemoryRouter initialEntries={["/journal"]}>
      <Routes>
        <Route path="/journal" element={<JournalPage displayName="Asha" onLogout={vi.fn()} />} />
        <Route path="/chat" element={<ChatProbe />} />
      </Routes>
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

describe("JournalPage: ask the AI", () => {
  it("opens a new chat with a question about the open entry", async () => {
    vi.mocked(api.getJournal).mockResolvedValue(one);
    vi.mocked(api.getJournalEntry).mockResolvedValue(full);
    open();

    fireEvent.click(await screen.findByRole("button", { name: /Proposal/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Ask AI about this entry" }));

    expect((await screen.findByTestId("chat")).textContent).toBe(
      "new chat: Summarize my journal entry from 2026-11-20",
    );
  });

  it("asks for a summary of the month", async () => {
    vi.mocked(api.getJournal).mockResolvedValue(one);
    open();

    fireEvent.click(await screen.findByRole("button", { name: "Summarize this month" }));

    expect((await screen.findByTestId("chat")).textContent).toBe(
      "new chat: Summarize my journal entries this month",
    );
  });

  it("offers nothing to ask about an empty journal", async () => {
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
