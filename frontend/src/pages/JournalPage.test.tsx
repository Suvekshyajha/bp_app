import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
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
const body = () => screen.getByLabelText("Entry text") as HTMLDivElement;
const written = () => body().textContent;
const write = (text: string) => {
  body().textContent = text;
  fireEvent.input(body());
};
const saveButton = () => screen.getByRole("button", { name: /save entry|saving/i }) as HTMLButtonElement;
const type = (element: Element, value: string) => fireEvent.change(element, { target: { value } });

describe("JournalPage", () => {
  it("invites a first entry and offers the navigation", async () => {
    open();

    expect(await screen.findByText(/write your first entry/i)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Chat" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Library" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Journal" }).getAttribute("aria-current")).toBe("page");
  });

  it("enables saving only once there is text, and counts words", () => {
    open();
    expect(saveButton().disabled).toBe(true);

    write("two words");

    expect(saveButton().disabled).toBe(false);
    expect(screen.getByText("2 words")).toBeTruthy();
  });

  it("saves, shows it as saved and reloads the list", async () => {
    open();
    await screen.findByText(/write your first entry/i);
    vi.mocked(api.getJournal).mockResolvedValue(one);

    type(title(), "Proposal");
    write("Finished it.");
    fireEvent.click(saveButton());

    expect(await screen.findByText("Saved")).toBeTruthy();
    expect(await screen.findByRole("button", { name: /Proposal/ })).toBeTruthy();
    expect(vi.mocked(api.saveJournalEntry).mock.calls[0][1]).toMatchObject({ title: "Proposal", content: "Finished it." });
  });

  it("keeps the draft when saving fails, and retries with the same id", async () => {
    vi.mocked(api.saveJournalEntry).mockRejectedValueOnce(new Error("The journal is unavailable."));
    open();

    write("Do not lose me");
    fireEvent.click(saveButton());

    expect((await screen.findByRole("alert")).textContent).toContain("unavailable");
    expect(written()).toBe("Do not lose me");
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
    await waitFor(() => expect(written()).toBe("Finished it."));

    write("Finished it well.");
    fireEvent.click(saveButton());

    await screen.findByText("Saved");
    expect(vi.mocked(api.saveJournalEntry).mock.calls[0]).toEqual(["e1", { title: "Proposal", content: "Finished it well.", entryDate: "2026-11-20", mood: 0, tags: [] }]);
  });

  it("asks before throwing away unsaved writing", () => {
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
    open();

    write("unsaved");
    fireEvent.click(screen.getByRole("button", { name: "New entry" }));

    expect(confirm).toHaveBeenCalled();
    expect(written()).toBe("unsaved");
    confirm.mockRestore();
  });

  it("moves focus to the editor for a new entry", async () => {
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(true);
    open();
    expect(screen.queryByRole("button", { name: "New entry" })).toBeNull(); // an empty one is already open

    write("old thoughts");
    fireEvent.click(screen.getByRole("button", { name: "New entry" }));

    await waitFor(() => expect(document.activeElement).toBe(title()));
    confirm.mockRestore();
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
    write("Finished it.");
    fireEvent.click(saveButton());

    expect(await screen.findByText("Saved")).toBeTruthy();
    expect(title().value).toBe("");
    expect(written()).toBe("");
    expect(screen.getByText("New journal entry")).toBeTruthy();

    write("The next one");
    fireEvent.click(saveButton());
    await waitFor(() => expect(vi.mocked(api.saveJournalEntry).mock.calls).toHaveLength(2));
    const calls = vi.mocked(api.saveJournalEntry).mock.calls;
    expect(calls[1][0]).not.toBe(calls[0][0]);
  });

  it("opens a recent entry at once, without asking the server", async () => {
    vi.mocked(api.getJournal).mockResolvedValue({ ...one, items: [{ ...row, content: "Finished it." }] });
    open();

    fireEvent.click(await screen.findByRole("button", { name: /Proposal/ }));

    expect(written()).toBe("Finished it.");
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

describe("JournalPage: search feels immediate", () => {
  const two = {
    items: [
      { id: "a", title: "Garden", entryDate: "2026-11-20", preview: "Tomatoes", content: "Tomatoes" },
      { id: "b", title: "Office", entryDate: "2026-11-19", preview: "Proposal", content: "Proposal" },
    ],
    total: 2, matched: 2,
  };
  const names = () => screen.queryAllByRole("listitem").map((li) => li.querySelector("strong")?.textContent);

  it("narrows the entries on screen at once and says it is still searching", async () => {
    vi.mocked(api.getJournal).mockResolvedValueOnce(two).mockReturnValue(new Promise(() => {}));
    open();
    await screen.findByText("Garden");

    type(screen.getByRole("searchbox"), "tomat");

    expect(names()).toEqual(["Garden"]);
    expect(screen.getByText("Searching…")).toBeTruthy();
    expect(screen.queryByText("No entries match.")).toBeNull();
  });

  it("searches at once when Enter is pressed", async () => {
    open();
    await screen.findByText(/write your first entry/i);
    fireEvent.click(screen.getByRole("button", { name: "Topic" }));
    type(screen.getByRole("searchbox"), "work");
    vi.mocked(api.getJournal).mockClear();

    fireEvent.keyDown(screen.getByRole("searchbox"), { key: "Enter" });

    await waitFor(() => expect(vi.mocked(api.getJournal).mock.lastCall?.[0]).toMatchObject({ query: "work" }), { timeout: 150 });
  });

  it("shows a search done before at once", async () => {
    const found = { items: [two.items[1]], total: 2, matched: 1 };
    vi.mocked(api.getJournal).mockImplementation(async (options) => (options.query ? found : two));
    open();
    await screen.findByText("Garden");
    type(screen.getByRole("searchbox"), "proposal");
    await waitFor(() => expect(screen.queryByText("Searching…")).toBeNull(), { timeout: 2000 });
    type(screen.getByRole("searchbox"), "");
    await screen.findByText("Garden");

    vi.mocked(api.getJournal).mockReturnValue(new Promise(() => {}));
    type(screen.getByRole("searchbox"), "proposal");
    fireEvent.keyDown(screen.getByRole("searchbox"), { key: "Enter" });

    expect(names()).toEqual(["Office"]);
  });
});

describe("JournalPage: pressing the chosen search kind again", () => {
  const box = () => screen.getByRole("searchbox") as HTMLInputElement;
  const press = (name: string) => fireEvent.click(screen.getByRole("button", { name }));

  it.each(["Keyword", "Topic"])("clears the %s search and shows the recent entries again", async (kind) => {
    open();
    await screen.findByText(/write your first entry/i);
    press(kind); // choose it (Keyword is already chosen: this clears nothing yet)
    type(box(), "tea");
    fireEvent.keyDown(box(), { key: "Enter" });
    await waitFor(() => expect(vi.mocked(api.getJournal).mock.lastCall?.[0]).toMatchObject({ query: "tea" }));

    press(kind);

    expect(box().value).toBe("");
    expect(document.activeElement).toBe(box());
    await waitFor(() => expect(vi.mocked(api.getJournal).mock.lastCall?.[0]).toMatchObject({ query: "" }));
  });

  it("keeps the words when switching to the other kind", async () => {
    open();
    type(box(), "tea");

    press("Topic");

    expect(box().value).toBe("tea");
  });
});

describe("JournalPage: opening a saved entry", () => {
  const full = { id: "e1", title: "Proposal", content: "Finished it.", entryDate: "2026-11-20" };

  it("fetches the text when the list shows there is some but did not send it", async () => {
    // A server that has not been restarted sends empty text with a preview
    vi.mocked(api.getJournal).mockResolvedValue({ ...one, items: [{ ...row, content: "" }] });
    vi.mocked(api.getJournalEntry).mockResolvedValue(full);
    open();

    fireEvent.click(await screen.findByRole("button", { name: /Proposal/ }));

    await waitFor(() => expect(written()).toBe("Finished it."));
    expect(title().value).toBe("Proposal");
    expect(screen.getByText("Edit journal entry")).toBeTruthy();
  });

  it("opens an entry that is only a title without asking again", async () => {
    vi.mocked(api.getJournal).mockResolvedValue({ ...one, items: [{ ...row, preview: "", content: "" }] });
    open();

    fireEvent.click(await screen.findByRole("button", { name: /Proposal/ }));

    expect(title().value).toBe("Proposal");
    expect(api.getJournalEntry).not.toHaveBeenCalled();
  });
});

describe("JournalPage: the saved entry shows in the list at once", () => {
  const listed = () => screen.queryAllByRole("listitem").map((li) => li.querySelector("strong")?.textContent);

  it("appears as soon as Save is pressed, marked as still saving", async () => {
    vi.mocked(api.saveJournalEntry).mockReturnValue(new Promise(() => {}));
    open();
    await screen.findByText(/write your first entry/i);

    type(title(), "Fresh");
    write("Just now");
    fireEvent.click(saveButton());

    expect(listed()).toEqual(["Fresh"]);
    expect(screen.getByText("1 entry")).toBeTruthy();
    expect(screen.getByRole("button", { name: /Fresh/ }).textContent).toContain("Saving…");
  });

  it("stays after saving while the list is still being fetched again", async () => {
    open();
    await screen.findByText(/write your first entry/i);
    vi.mocked(api.getJournal).mockReturnValue(new Promise(() => {}));

    type(title(), "Fresh");
    fireEvent.click(saveButton());
    await screen.findByText("Saved");

    expect(listed()).toEqual(["Fresh"]);
    expect(screen.queryByText("Saving…")).toBeNull();
  });

  it("is taken off again if saving fails", async () => {
    vi.mocked(api.saveJournalEntry).mockRejectedValue(new Error("HTTP 503"));
    open();
    await screen.findByText(/write your first entry/i);

    type(title(), "Fresh");
    fireEvent.click(saveButton());

    await screen.findByRole("alert");
    expect(listed()).toEqual([]);
    expect(title().value).toBe("Fresh");
  });

  it("shows an opened entry formatted, without its marks", async () => {
    vi.mocked(api.getJournal).mockResolvedValue({ ...one, items: [{ ...row, content: "a **big** day" }] });
    open();

    fireEvent.click(await screen.findByRole("button", { name: /Proposal/ }));

    expect(written()).toBe("a big day");
    expect(body().querySelector("b")?.textContent).toBe("big");
  });
});

describe("JournalPage: a slow opening never replaces a later choice", () => {
  it("keeps the new entry the user started while an old one was loading", async () => {
    vi.mocked(api.getJournal).mockResolvedValue({ ...one, items: [{ ...row, content: undefined }] });
    let arrive!: (entry: Awaited<ReturnType<typeof api.getJournalEntry>>) => void;
    vi.mocked(api.getJournalEntry).mockReturnValue(new Promise((resolve) => (arrive = resolve)));
    open();
    fireEvent.click(await screen.findByRole("button", { name: /Proposal/ }));

    fireEvent.click(screen.getByRole("button", { name: /New entry/ }));
    await act(async () => arrive({ id: "e1", title: "Proposal", content: "Old text", entryDate: "2026-11-20" }));

    expect(title().value).toBe("");
    expect(screen.getByText("New journal entry")).toBeTruthy();
  });
});
