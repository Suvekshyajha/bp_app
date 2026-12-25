import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import { useState } from "react";
import { MemoryRouter, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Conversation } from "../types";
import { useChatAddress } from "./useChatAddress";

afterEach(cleanup);

const chat = (id: string, isLocal = false): Conversation => ({ id, title: id, createdAt: "", updatedAt: "", isLocal });

function open(address: string, selected: string, more: Conversation[] = [], space = false) {
  const leaveSpace = vi.fn();
  const view = renderHook(
    () => {
      const [list, setList] = useState([chat("blank", true), chat("a"), chat("b")]);
      const [selectedId, select] = useState(selected);
      const [hasMore, setHasMore] = useState(more.length > 0);
      const [inSpace, setInSpace] = useState(space);

      useChatAddress({
        selectedId, conversations: list, status: "ready", hasMore, loadingMore: false, select, inSpace,
        loadMore: async () => { setList((now) => [...now, ...more]); setHasMore(false); },
        create: () => { select("blank"); return "blank"; },
        leaveSpace: () => { leaveSpace(); setInSpace(false); },
      });

      return { selectedId, select, setList, go: useNavigate(), path: useLocation().pathname };
    },
    {
      wrapper: ({ children }) => (
        <MemoryRouter initialEntries={["/study", address]} initialIndex={1}>
          <Routes><Route path="/chat/:chatId?" element={children} /><Route path="*" element={null} /></Routes>
        </MemoryRouter>
      ),
    },
  );

  return { now: () => view.result.current, leaveSpace };
}

describe("useChatAddress", () => {
  it("names the open chat, and Back and Forward go from chat to chat", async () => {
    const { now } = open("/chat", "a");
    await waitFor(() => expect(now().path).toBe("/chat/a"));

    act(() => now().select("b"));
    await waitFor(() => expect(now().path).toBe("/chat/b"));

    act(() => void now().go(-1));
    await waitFor(() => expect(now().selectedId).toBe("a"));
    act(() => void now().go(1));
    await waitFor(() => expect(now().selectedId).toBe("b"));
  });

  it("opens the chat of the address, also one on an older page", async () => {
    const { now } = open("/chat/old", "a", [chat("old")]);

    await waitFor(() => expect(now().selectedId).toBe("old"));
    expect(now().path).toBe("/chat/old");
  });

  it("goes back to the open chat for an address that is not one of the user's chats", async () => {
    const { now } = open("/chat/somebody-elses", "a");

    await waitFor(() => expect(now().path).toBe("/chat/a"));
    expect(now().selectedId).toBe("a");
  });

  it("looks outside the space before it gives up", async () => {
    const { now, leaveSpace } = open("/chat/other", "a", [], true);

    await waitFor(() => expect(now().path).toBe("/chat/a"));
    expect(leaveSpace).toHaveBeenCalledTimes(1);
  });

  it("keeps a new chat at /chat until its first message is saved, and that is not a step back", async () => {
    const { now } = open("/chat/a", "a");
    act(() => now().select("blank"));
    await waitFor(() => expect(now().path).toBe("/chat"));

    act(() => now().setList((list) => list.map((item) => ({ ...item, isLocal: false }))));
    await waitFor(() => expect(now().path).toBe("/chat/blank"));

    act(() => void now().go(-1));
    await waitFor(() => expect(now().selectedId).toBe("a"));
  });

  it("stays in the open chat when the menu's Chat link is pressed", async () => {
    const { now } = open("/chat/a", "a");

    act(() => void now().go("/chat"));
    await waitFor(() => expect(now().path).toBe("/chat/a"));
    expect(now().selectedId).toBe("a");
  });
});
