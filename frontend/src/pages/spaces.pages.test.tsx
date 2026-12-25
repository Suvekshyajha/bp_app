// The chat, journal and tracker pages inside a space
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import * as api from "../api";
import { SpaceProvider } from "../components/SpaceProvider";
import type { TrackerList } from "../types";
import { ChatPage } from "./ChatPage";
import { ExpensePage } from "./ExpensePage";
import { JournalPage } from "./JournalPage";

const socket = vi.hoisted(() => ({ send: vi.fn() }));

vi.mock("../hooks/useChatSocket", async (original) => ({
  ...(await original<typeof import("../hooks/useChatSocket")>()),
  useChatSocket: () => ({ status: "connected", send: socket.send, cancel: vi.fn() }),
}));
vi.mock("../api", async (original) => ({
  ...(await original<typeof import("../api")>()),
  getSpaces: vi.fn(), getHealth: vi.fn(), getConversations: vi.fn(), getMessages: vi.fn(), getDocuments: vi.fn(), moveConversation: vi.fn(),
  getJournal: vi.fn(), getJournalDays: vi.fn(), saveJournalEntry: vi.fn(), summarizeJournal: vi.fn(), moveJournalEntry: vi.fn(),
  getTrackerLists: vi.fn(), createTrackerList: vi.fn(), moveTrackerList: vi.fn(),
  getRecords: vi.fn(), getRecordTotals: vi.fn(), getRecordUnits: vi.fn(), getBudget: vi.fn(),
}));

const chat = (id: string, space_id: string) => ({ id, title: id, created_at: "2026-11-01T10:00:00Z", updated_at: "2026-11-01T11:00:00Z", space_id });
const list = (id: string, spaceId: string | null, isDefault = false): TrackerList =>
  ({ id, name: id, kind: "spending", isDefault, count: 0, checklist: false, spaceId });
const entry = (title: string, spaceId: string | null) =>
  ({ id: title, title, entryDate: "2026-12-01", preview: "text", content: "text", spaceId });

beforeEach(() => {
  Element.prototype.scrollIntoView = vi.fn(); // jsdom has none
  localStorage.clear();
  localStorage.setItem("activeSpace.u1", "s1");
  vi.mocked(api.getSpaces).mockResolvedValue([{ id: "s1", name: "Exams" }, { id: "s2", name: "Home" }]);
  vi.mocked(api.getHealth).mockResolvedValue({ status: "ok" });
  vi.mocked(api.getConversations).mockImplementation(async (_c, _l, space) => ({
    items: [chat("exam chat", "s1"), chat("home chat", "s2")].filter((item) => !space || item.space_id === space), next_cursor: null,
  }));
  vi.mocked(api.getMessages).mockResolvedValue({ items: [], next_cursor: null });
  vi.mocked(api.getDocuments).mockResolvedValue([]);
  vi.mocked(api.getJournal).mockImplementation(async ({ spaceId }) => {
    const items = [entry("exam entry", "s1"), entry("home entry", "s2")].filter((item) => !spaceId || item.spaceId === spaceId);
    return { items, total: items.length, matched: items.length };
  });
  vi.mocked(api.getJournalDays).mockResolvedValue([]);
  vi.mocked(api.saveJournalEntry).mockImplementation(async (id, saved) => ({ id, ...saved }));
  vi.mocked(api.summarizeJournal).mockResolvedValue({ text: "", used: [], matched: 0 });
  vi.mocked(api.getTrackerLists).mockResolvedValue([list("Expenses", null, true), list("Books", "s1"), list("Food", "s2")]);
  vi.mocked(api.createTrackerList).mockImplementation(async (name, _k, _c, space) => list(name, space ?? null));
  vi.mocked(api.getRecords).mockResolvedValue({ items: [], total: 0, matched: 0 });
  vi.mocked(api.getRecordTotals).mockResolvedValue([]);
  vi.mocked(api.getRecordUnits).mockResolvedValue([]);
  vi.mocked(api.getBudget).mockRejectedValue(new api.NotFoundError());
  socket.send.mockResolvedValue({ answer: "ok", results: [] });
});

afterEach(cleanup);

function open(page: ReactElement, at = "/") {
  render(
    <MemoryRouter initialEntries={[at]}>
      <SpaceProvider userId="u1" onAuthError={vi.fn()}>{page}</SpaceProvider>
    </MemoryRouter>,
  );
}

const go = async (space: string) =>
  act(async () => void fireEvent.change(screen.getByRole("combobox", { name: "Space" }), { target: { value: space } }));
const move = (name: string, space: string) =>
  fireEvent.change(screen.getByRole("combobox", { name: `Move ${name} to a space` }), { target: { value: space } });
const button = (name: string | RegExp) => screen.queryByRole("button", { name });

describe("the chat page", () => {
  const page = <ChatPage identity={{ userId: "u1", displayName: "Asha", email: "a@example.com" }} onLogout={vi.fn()} />;

  async function ask(text: string) {
    const box = document.getElementById("chat-message-input")!;
    fireEvent.change(box, { target: { value: text } });
    fireEvent.keyDown(box, { key: "Enter" });
    await waitFor(() => expect(socket.send).toHaveBeenCalled());
    return socket.send.mock.lastCall![0];
  }

  it("sends the space with a new chat's question, and shows which space it is in", async () => {
    open(page);
    await screen.findByText("exam chat");
    expect(screen.queryByText("home chat")).toBeNull();
    expect(screen.getByText("SPACE: Exams")).toBeTruthy();
    expect(await ask("hello")).toMatchObject({ query: "hello", space_id: "s1" });
  });

  it("sends no space for a chat the server has", async () => {
    open(page);
    fireEvent.click(await screen.findByText("exam chat"));
    await waitFor(() => expect(api.getMessages).toHaveBeenCalled());
    await act(async () => {});
    expect(await ask("again")).not.toHaveProperty("space_id");
  });

  it("sends no space on All spaces", async () => {
    localStorage.clear();
    open(page);
    await screen.findByText("home chat");
    expect(await ask("hello")).not.toHaveProperty("space_id");
  });

  it("moves a chat out of the list", async () => {
    vi.mocked(api.moveConversation).mockResolvedValue();
    open(page);
    await screen.findByText("exam chat");
    move("exam chat", "s2");

    await waitFor(() => expect(screen.queryByText("exam chat")).toBeNull());
    expect(api.moveConversation).toHaveBeenCalledWith("exam chat", "s2");
  });
});

describe("the journal page", () => {
  const page = <JournalPage displayName="Asha" onLogout={vi.fn()} />;

  it("lists, counts days and summarizes inside the space, and lets go of it on All", async () => {
    open(page);
    await screen.findByText("exam entry");
    expect(screen.queryByText("home entry")).toBeNull();
    expect(vi.mocked(api.getJournalDays).mock.calls.every((call) => call[2] === "s1")).toBe(true);

    fireEvent.click(button("Summarize this week")!);
    await waitFor(() => expect(vi.mocked(api.summarizeJournal).mock.lastCall![0]).toMatchObject({ spaceId: "s1" }));

    await go("");
    expect(await screen.findByText("home entry")).toBeTruthy();
    expect(vi.mocked(api.getJournal).mock.lastCall![0]).not.toHaveProperty("spaceId");
  });

  it("keeps unsaved writing when the space changes, and saves it in the one that is open", async () => {
    open(page);
    await screen.findByText("exam entry");
    fireEvent.change(screen.getByLabelText("Entry title"), { target: { value: "Thoughts" } });
    await go("s2");
    await screen.findByText("home entry");
    fireEvent.click(button("Save entry")!);

    await waitFor(() => expect(api.saveJournalEntry).toHaveBeenCalled());
    expect(vi.mocked(api.saveJournalEntry).mock.lastCall![1]).toMatchObject({ title: "Thoughts", spaceId: "s2" });
  });

  it("does not name a space when an entry that exists is saved", async () => {
    open(page);
    fireEvent.click(await screen.findByText("exam entry"));
    fireEvent.change(screen.getByLabelText("Entry title"), { target: { value: "New title" } });
    fireEvent.click(button("Save entry")!);

    await waitFor(() => expect(api.saveJournalEntry).toHaveBeenCalled());
    expect(vi.mocked(api.saveJournalEntry).mock.lastCall![1]).not.toHaveProperty("spaceId");
  });

  it("moves the open entry and reads the list again", async () => {
    vi.mocked(api.moveJournalEntry).mockResolvedValue();
    open(page);
    fireEvent.click(await screen.findByText("exam entry"));
    const before = vi.mocked(api.getJournal).mock.calls.length;
    move("this entry", "s2");

    await waitFor(() => expect(vi.mocked(api.getJournal).mock.calls.length).toBeGreaterThan(before));
    expect(api.moveJournalEntry).toHaveBeenCalledWith("exam entry", "s2");
  });
});

describe("the tracker page", () => {
  const page = <ExpensePage displayName="Asha" onLogout={vi.fn()} />;
  const tab = (name: string) => button(new RegExp("^" + name + " \\("));

  it("shows the space's lists and opens one of them", async () => {
    open(page);
    await screen.findByRole("heading", { name: "Books" });
    expect([tab("Food"), tab("Expenses")]).toEqual([null, null]);

    await go("s2");
    expect(await screen.findByRole("heading", { name: "Food" })).toBeTruthy();
    await waitFor(() => expect(vi.mocked(api.getRecords).mock.lastCall![0].listId).toBe("Food"));

    await go("");
    expect(tab("Expenses") && tab("Books") && tab("Food")).toBeTruthy();
  });

  it("creates a list in the space", async () => {
    open(page);
    await screen.findByRole("heading", { name: "Books" });
    fireEvent.click(button("New list")!);
    fireEvent.change(screen.getByLabelText("New list name"), { target: { value: "Pens" } });
    fireEvent.click(button("Create list")!);

    expect(await screen.findByRole("heading", { name: "Pens" })).toBeTruthy();
    expect(api.createTrackerList).toHaveBeenCalledWith("Pens", "spending", false, "s1");
  });

  it("moves its only list away and offers to make one", async () => {
    vi.mocked(api.moveTrackerList).mockResolvedValue();
    open(page);
    await screen.findByRole("heading", { name: "Books" });
    move("Books", "s2");

    expect(await screen.findByText(/No lists in this space yet/)).toBeTruthy();
    expect(button("New list")).toBeTruthy();
    expect(screen.queryByRole("region", { name: "Records" })).toBeNull(); // nothing to add a record to
  });

  it("opens a list that a link names, even from another space", async () => {
    open(page, "/expenses?list=Food");

    expect(await screen.findByRole("heading", { name: "Food" })).toBeTruthy();
    expect(screen.getByRole<HTMLSelectElement>("combobox", { name: "Space" }).value).toBe("");
  });
});
