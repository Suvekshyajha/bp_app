import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "./api";

const SPACE = "22222222-2222-4333-8444-555555555555";

function answer(body: unknown, status = 200) {
  const fetchMock = vi.fn<(url: string, options?: RequestInit) => Promise<Response>>(async () =>
    new Response(status === 204 ? null : JSON.stringify(body), { status }));
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

const sent = (mock: ReturnType<typeof answer>) => {
  const [url, options] = mock.mock.calls.at(-1)!;
  return {
    path: url.replace(/^https?:\/\/[^/]+/, ""),
    method: options?.method ?? "GET",
    body: typeof options?.body === "string" ? JSON.parse(options.body) : undefined,
  };
};

afterEach(() => vi.unstubAllGlobals());

const PAGE = { items: [], next_cursor: null };
const LIST = { id: "l", name: "Books", kind: "spending", is_default: false, count: 0, space_id: SPACE };
const ENTRY = { id: "e", title: "t", content: "c", entry_date: "2026-12-01", space_id: SPACE };
const FILE = new File(["x"], "a.txt");
const WRITTEN = { title: "t", content: "c", entryDate: "2026-12-01" };

describe("the space endpoints", () => {
  it("lists, creates, renames and deletes", async () => {
    let mock = answer({ spaces: [{ id: SPACE, name: "Exams" }] });
    expect(await api.getSpaces()).toEqual([{ id: SPACE, name: "Exams" }]);
    expect(sent(mock)).toMatchObject({ path: "/api/spaces", method: "GET" });

    mock = answer({ id: SPACE, name: "Exams" }, 201);
    expect(await api.createSpace("Exams")).toEqual({ id: SPACE, name: "Exams" });
    expect(sent(mock)).toEqual({ path: "/api/spaces", method: "POST", body: { name: "Exams" } });

    mock = answer({ id: SPACE, name: "Finals" });
    await api.renameSpace(SPACE, "Finals");
    expect(sent(mock)).toEqual({ path: "/api/spaces/" + SPACE, method: "PATCH", body: { name: "Finals" } });

    mock = answer(null, 204);
    await api.deleteSpace(SPACE);
    expect(sent(mock)).toMatchObject({ path: "/api/spaces/" + SPACE, method: "DELETE" });
  });

  it("passes on the server's reason for a name it refuses", async () => {
    answer({ detail: "You already have a space with that name." }, 409);
    await expect(api.createSpace("Exams")).rejects.toThrow("You already have a space with that name.");
  });

  it.each([
    ["conversations", api.moveConversation], ["documents", api.moveDocument],
    ["records/lists", api.moveTrackerList], ["journal", api.moveJournalEntry],
  ])("moves %s into a space and out again", async (path, move) => {
    const mock = answer({ id: "x", space_id: SPACE });
    await move("x", SPACE);
    expect(sent(mock)).toEqual({ path: `/api/${path}/x/space`, method: "PUT", body: { space_id: SPACE } });
    await move("x", null);
    expect(sent(mock).body).toEqual({ space_id: null });
  });
});

describe("the space on other calls", () => {
  const calls: [string, unknown, (space?: string | null) => Promise<unknown>][] = [
    ["the chat list", PAGE, (space) => api.getConversations(null, undefined, space)],
    ["an upload", { id: "d", filename: "a.txt", status: "pending", created_at: null }, (space) => api.uploadDocument(FILE, undefined, space)],
    ["a new list", LIST, (space) => api.createTrackerList("Books", "spending", false, space)],
    ["the journal", { items: [], total: 0, matched: 0 }, (space) => api.getJournal({ spaceId: space })],
    ["the journal's days", { days: [] }, (space) => api.getJournalDays("2026-12-01", "2026-12-31", space)],
    ["a new entry", ENTRY, (space) => api.saveJournalEntry("e", { ...WRITTEN, spaceId: space })],
    ["a journal summary", { text: "", used: [], matched: 0 }, (space) => api.summarizeJournal({ topic: "work", spaceId: space })],
  ];

  it.each(calls)("%s names the space only when there is one", async (_name, body, call) => {
    const mock = answer(body);

    await call(SPACE);
    const inside = sent(mock);
    expect(JSON.stringify([inside.path, inside.body])).toContain(SPACE);

    for (const none of [undefined, null]) {
      await call(none);
      const outside = sent(mock);
      expect(JSON.stringify([outside.path, outside.body])).not.toContain("space_id");
    }
  });

  it("reads the space of documents, lists and entries, with none as null", async () => {
    answer([{ id: "d", filename: "a", status: "ready", created_at: null, space_id: SPACE }, { id: "e", filename: "b", status: "ready", created_at: null, space_id: null }]);
    expect((await api.getDocuments()).map((item) => item.spaceId)).toEqual([SPACE, null]);

    answer({ lists: [LIST, { ...LIST, space_id: "" }] });
    expect((await api.getTrackerLists()).map((item) => item.spaceId)).toEqual([SPACE, null]);

    answer({ items: [{ ...ENTRY, preview: "c" }], total: 1, matched: 1 });
    expect((await api.getJournal({})).items[0].spaceId).toBe(SPACE);

    answer({ ...ENTRY, space_id: "" });
    expect((await api.getJournalEntry("e")).spaceId).toBeNull();
  });
});
