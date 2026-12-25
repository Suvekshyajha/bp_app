import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { getConversations } from "../api";
import { useConversations } from "./useConversations";

vi.mock("../api", async (original) => ({ ...(await original<typeof import("../api")>()), getConversations: vi.fn() }));

const chat = (id: string, space_id = "") => ({
  id, title: id, created_at: "2026-11-01T10:00:00Z", updated_at: "2026-11-01T11:00:00Z", space_id,
});
const ALL = [chat("exam", "s1"), chat("home", "s2"), chat("loose")];

beforeEach(() => {
  localStorage.clear();
  vi.mocked(getConversations).mockImplementation(async (_cursor, _limit, space) => ({
    items: ALL.filter((item) => !space || item.space_id === space), next_cursor: null,
  }));
});

afterEach(() => localStorage.clear());

function open(space: string | null) {
  return renderHook(({ space }) => useConversations(undefined, false, space), { initialProps: { space } });
}

type Hook = ReturnType<typeof open>;
const listed = ({ result }: Hook) => result.current.conversations.filter((item) => !item.isLocal).map((item) => item.id);
const openChat = ({ result }: Hook) => result.current.conversations.find((item) => item.id === result.current.selectedId)!;
const ready = (hook: Hook) => waitFor(() => expect(hook.result.current.status).toBe("ready"));

describe("the chats of a space", () => {
  it("asks for that space only, and for no space on All", async () => {
    const hook = open("s1");
    await ready(hook);
    expect(listed(hook)).toEqual(["exam"]);

    hook.rerender({ space: null });
    expect(listed(hook)).toEqual([]); // nothing left over while the new list loads
    await ready(hook);
    expect(listed(hook)).toEqual(["exam", "home", "loose"]);
    expect(vi.mocked(getConversations).mock.calls.at(-1)).toEqual([]);
  });

  it("makes new chats in the active space", async () => {
    const hook = open("s1");
    await ready(hook);
    expect(openChat(hook)).toMatchObject({ isLocal: true, spaceId: "s1" });

    act(() => hook.result.current.selectConversation("exam"));
    act(() => void hook.result.current.createConversation());
    expect(openChat(hook)).toMatchObject({ isLocal: true, spaceId: "s1" });

    hook.rerender({ space: "s2" });
    expect(openChat(hook)).toMatchObject({ isLocal: true, spaceId: "s2" });
  });

  it("opens the same chat again if the new space holds it, else a new one", async () => {
    const hook = open("s1");
    await ready(hook);
    act(() => hook.result.current.selectConversation("exam"));

    hook.rerender({ space: null });
    await ready(hook);
    expect(hook.result.current.selectedId).toBe("exam");

    hook.rerender({ space: "s2" });
    await ready(hook);
    expect(openChat(hook).isLocal).toBe(true);
  });

  it("ignores a list that arrives after the space was left", async () => {
    let late!: (page: Awaited<ReturnType<typeof getConversations>>) => void;
    vi.mocked(getConversations).mockImplementationOnce(() => new Promise((resolve) => (late = resolve)));
    const hook = open("s1");
    hook.rerender({ space: "s2" });
    await ready(hook);
    await act(async () => late({ items: [chat("exam", "s1")], next_cursor: "more" }));

    expect(listed(hook)).toEqual(["home"]);
    expect(hook.result.current.hasMore).toBe(false);
  });

  it("takes a moved chat off a space's list, and opens a new chat if it was open", async () => {
    const hook = open("s1");
    await ready(hook);
    act(() => hook.result.current.selectConversation("exam"));
    act(() => hook.result.current.setConversationSpace("exam", "s2"));

    expect(listed(hook)).toEqual([]);
    expect(openChat(hook)).toMatchObject({ isLocal: true, spaceId: "s1" });
  });

  it("keeps a moved chat on All, with its new space", async () => {
    const hook = open(null);
    await ready(hook);
    act(() => hook.result.current.setConversationSpace("loose", "s1"));

    expect(hook.result.current.conversations.find((item) => item.id === "loose")?.spaceId).toBe("s1");
  });

  it("puts a continued chat in the space of the first one", async () => {
    const hook = open(null);
    await ready(hook);
    act(() => hook.result.current.addContinuedConversation("exam", { conversation_id: "next", title: "exam (2)" }));

    expect(openChat(hook)).toMatchObject({ id: "next", spaceId: "s1" });
  });
});
