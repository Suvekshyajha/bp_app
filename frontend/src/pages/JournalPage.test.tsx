import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import * as api from "../api";
import { JournalPage } from "./JournalPage";

vi.mock("../api", async (original) => ({
  ...(await original<typeof import("../api")>()),
  getJournal: vi.fn(),
  getJournalEntry: vi.fn(),
  saveJournalEntry: vi.fn(),
  deleteJournalEntry: vi.fn(),
}));

const row = { id: "e1", title: "Proposal", entryDate: "2026-11-20", preview: "Finished it." };
const none = { items: [], total: 0, matched: 0 };
const one = { items: [row], total: 1, matched: 1 };

beforeEach(() => {
  vi.mocked(api.getJournal).mockResolvedValue(none);
  vi.mocked(api.saveJournalEntry).mockImplementation(async (id, entry) => ({ id, ...entry }));
});

afterEach(() => {
  cleanup();
  vi.resetAllMocks();
});

function open() {
  const onLogout = vi.fn();
  render(
    <MemoryRouter initialEntries={["/journal"]}>
      <JournalPage displayName="Asha" onLogout={onLogout} />
    </MemoryRouter>,
  );
  return onLogout;
}

const title = () => screen.getByLabelText("Entry title") as HTMLInputElement;
const body = () => screen.getByLabelText("Entry text") as HTMLTextAreaElement;
const saveButton = () => screen.getByRole("button", { name: /save entry|saving/i }) as HTMLButtonElement;
const type = (element: Element, value: string) => fireEvent.change(element, { target: { value } });

describe("JournalPage", () => {
  it("invites a first entry and offers the navigation", async () => {
    open();

    expect(await screen.findByText(/write your first entry/i)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Back to chat" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Library" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Journal" }).getAttribute("aria-current")).toBe("page");
  });

  it("enables saving only once there is text, and counts words", () => {
    open();
    expect(saveButton().disabled).toBe(true);

    type(body(), "two words");

    expect(saveButton().disabled).toBe(false);
    expect(screen.getByText("2 words")).toBeTruthy();
  });

  it("saves, shows it as saved and reloads the list", async () => {
    open();
    await screen.findByText(/write your first entry/i);
    vi.mocked(api.getJournal).mockResolvedValue(one);

    type(title(), "Proposal");
    type(body(), "Finished it.");
    fireEvent.click(saveButton());

    expect(await screen.findByText("Saved")).toBeTruthy();
    expect(await screen.findByRole("button", { name: /Proposal/ })).toBeTruthy();
    expect(vi.mocked(api.saveJournalEntry).mock.calls[0][1]).toMatchObject({ title: "Proposal", content: "Finished it." });
  });

  it("keeps the draft when saving fails, and retries with the same id", async () => {
    vi.mocked(api.saveJournalEntry).mockRejectedValueOnce(new Error("The journal is unavailable."));
    open();

    type(body(), "Do not lose me");
    fireEvent.click(saveButton());

    expect((await screen.findByRole("alert")).textContent).toContain("unavailable");
    expect(body().value).toBe("Do not lose me");
    expect(screen.queryByText("Saved")).toBeNull();

    fireEvent.click(saveButton());
    await screen.findByText("Saved");
    const calls = vi.mocked(api.saveJournalEntry).mock.calls;
    expect(calls[1][0]).toBe(calls[0][0]);
  });

  it("searches and filters through the server", async () => {
    open();
    await screen.findByText(/write your first entry/i);

    type(screen.getByRole("searchbox"), "tea");
    await waitFor(() => expect(vi.mocked(api.getJournal).mock.lastCall?.[0]).toMatchObject({ query: "tea" }));

    fireEvent.click(screen.getByRole("button", { name: "This month" }));
    await waitFor(() => expect(vi.mocked(api.getJournal).mock.lastCall?.[0].from).toMatch(/-01$/));
  });

  it("opens an entry for editing and keeps its date and id", async () => {
    vi.mocked(api.getJournal).mockResolvedValue(one);
    vi.mocked(api.getJournalEntry).mockResolvedValue({ id: "e1", title: "Proposal", content: "Finished it.", entryDate: "2026-11-20" });
    open();

    fireEvent.click(await screen.findByRole("button", { name: /Proposal/ }));
    await waitFor(() => expect(body().value).toBe("Finished it."));

    type(body(), "Finished it well.");
    fireEvent.click(saveButton());

    await screen.findByText("Saved");
    expect(vi.mocked(api.saveJournalEntry).mock.calls[0]).toEqual(["e1", { title: "Proposal", content: "Finished it well.", entryDate: "2026-11-20" }]);
  });

  it("asks before throwing away unsaved writing", () => {
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
    open();

    type(body(), "unsaved");
    fireEvent.click(screen.getByRole("button", { name: "New entry" }));

    expect(confirm).toHaveBeenCalled();
    expect(body().value).toBe("unsaved");
    confirm.mockRestore();
  });

  it("moves focus to the editor for a new entry", () => {
    open();

    fireEvent.click(screen.getByRole("button", { name: "New entry" }));

    expect(document.activeElement).toBe(title());
  });

  it("offers all entries when more match than are shown", async () => {
    vi.mocked(api.getJournal).mockResolvedValue({ items: [row], total: 9, matched: 9 });
    open();

    fireEvent.click(await screen.findByRole("button", { name: "View all entries" }));

    await waitFor(() => expect(vi.mocked(api.getJournal).mock.lastCall?.[0].limit).toBe(1000));
  });

  it("logs out when the session has ended", async () => {
    vi.mocked(api.getJournal).mockRejectedValue(new api.UnauthorizedError());
    const onLogout = open();

    await waitFor(() => expect(onLogout).toHaveBeenCalled());
  });
});

describe("JournalPage: speed, search kinds and what follows a save", () => {
  it("gives a blank new entry after saving", async () => {
    open();
    type(title(), "Proposal");
    type(body(), "Finished it.");
    fireEvent.click(saveButton());

    expect(await screen.findByText("Saved")).toBeTruthy();
    expect(title().value).toBe("");
    expect(body().value).toBe("");
    expect(screen.getByText("New journal entry")).toBeTruthy();

    type(body(), "The next one");
    fireEvent.click(saveButton());
    await waitFor(() => expect(vi.mocked(api.saveJournalEntry).mock.calls).toHaveLength(2));
    const calls = vi.mocked(api.saveJournalEntry).mock.calls;
    expect(calls[1][0]).not.toBe(calls[0][0]);
  });

  it("opens a recent entry at once, without asking the server", async () => {
    vi.mocked(api.getJournal).mockResolvedValue({ ...one, items: [{ ...row, content: "Finished it." }] });
    open();

    fireEvent.click(await screen.findByRole("button", { name: /Proposal/ }));

    expect(body().value).toBe("Finished it.");
    expect(api.getJournalEntry).not.toHaveBeenCalled();
  });

  it("says it is opening while a longer list fetches the text", async () => {
    vi.mocked(api.getJournal).mockResolvedValue(one);
    vi.mocked(api.getJournalEntry).mockReturnValue(new Promise(() => {}));
    open();

    fireEvent.click(await screen.findByRole("button", { name: /Proposal/ }));

    expect(await screen.findByText("Opening…")).toBeTruthy();
    expect(saveButton().disabled).toBe(true);
  });

  it("searches by keyword or by topic", async () => {
    open();
    await screen.findByText(/write your first entry/i);

    fireEvent.click(screen.getByRole("button", { name: "Topic" }));
    type(screen.getByRole("searchbox"), "work");

    await waitFor(
      () => expect(vi.mocked(api.getJournal).mock.lastCall?.[0]).toMatchObject({ query: "work", mode: "topic" }),
      { timeout: 2000 },
    );
  });

  it("does not call a failed topic search an empty journal", async () => {
    open();
    await screen.findByText(/write your first entry/i);
    vi.mocked(api.getJournal).mockRejectedValue(new Error("HTTP 503"));

    fireEvent.click(screen.getByRole("button", { name: "Topic" }));
    type(screen.getByRole("searchbox"), "work");

    expect(await screen.findByText(/topic search is not available/i, {}, { timeout: 2000 })).toBeTruthy();
    expect(screen.queryByText(/no entries/i)).toBeNull();
  });
});
