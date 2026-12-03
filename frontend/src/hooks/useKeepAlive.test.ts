// @vitest-environment jsdom
import { cleanup, fireEvent, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { UnauthorizedError, getMe } from "../api";
import { KEEP_ALIVE_MS, useKeepAlive } from "./useKeepAlive";

vi.mock("../api", async (original) => ({
  ...(await original<typeof import("../api")>()),
  getMe: vi.fn(),
}));

const me = vi.mocked(getMe);

beforeEach(() => {
  vi.useFakeTimers();
  me.mockReset();
  me.mockResolvedValue({ user_id: "u", username: "n", email: "e" });
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("staying logged in while the app is used", () => {
  it("tells the server about activity, at most once per interval", () => {
    renderHook(() => useKeepAlive(true, vi.fn()));

    fireEvent.keyDown(window);
    expect(me).not.toHaveBeenCalled(); // the page has only just loaded

    vi.advanceTimersByTime(KEEP_ALIVE_MS);
    fireEvent.keyDown(window);
    fireEvent.pointerDown(window);
    expect(me).toHaveBeenCalledTimes(1);

    vi.advanceTimersByTime(KEEP_ALIVE_MS);
    fireEvent.scroll(window);
    expect(me).toHaveBeenCalledTimes(2);
  });

  it("says nothing while nobody touches the page, or when logged out", () => {
    renderHook(() => useKeepAlive(true, vi.fn()));
    vi.advanceTimersByTime(KEEP_ALIVE_MS * 20);
    cleanup();

    renderHook(() => useKeepAlive(false, vi.fn()));
    vi.advanceTimersByTime(KEEP_ALIVE_MS);
    fireEvent.keyDown(window);

    expect(me).not.toHaveBeenCalled();
  });

  it("logs out when the session has already ended", async () => {
    me.mockRejectedValue(new UnauthorizedError());
    const ended = vi.fn();
    renderHook(() => useKeepAlive(true, ended));

    vi.advanceTimersByTime(KEEP_ALIVE_MS);
    fireEvent.keyDown(window);
    await vi.runAllTimersAsync();

    expect(ended).toHaveBeenCalled();
  });
});
