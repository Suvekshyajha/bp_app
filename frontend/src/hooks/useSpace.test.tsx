import { useEffect } from "react";
import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import * as api from "../api";
import { SpaceProvider } from "../components/SpaceProvider";
import { useSpace } from "./useSpace";

vi.mock("../api", async (original) => ({ ...(await original<typeof import("../api")>()), getSpaces: vi.fn() }));

const EXAMS = { id: "s1", name: "Exams" };
const HOME = { id: "s2", name: "Home" };
const KEY = "activeSpace.u1";
const seen: (string | null)[] = []; // every space a page was drawn with
const handle: { space: ReturnType<typeof useSpace> | null } = { space: null };

function Page() {
  const space = useSpace();

  useEffect(() => {
    handle.space = space;
    seen.push(space.active);
  }, [space]);

  return <p>{"active: " + (space.active ?? "all") + ", spaces: " + space.spaces.length}</p>;
}

function open(onAuthError = vi.fn()) {
  render(<SpaceProvider userId="u1" onAuthError={onAuthError}><Page /></SpaceProvider>);
  return onAuthError;
}

// The text can be on screen a moment before the effects of that drawing have run
async function shown(text: string) {
  await screen.findByText(text);
  await act(async () => {});
}

beforeEach(() => {
  handle.space = null;
  localStorage.clear();
  seen.length = 0;
  vi.mocked(api.getSpaces).mockResolvedValue([EXAMS, HOME]);
});

afterEach(cleanup);

describe("the active space", () => {
  it("starts on All and remembers a choice", async () => {
    open();
    await shown("active: all, spaces: 2");

    act(() => handle.space!.setActive("s2"));
    expect(screen.getByText("active: s2, spaces: 2")).toBeTruthy();
    expect(localStorage.getItem(KEY)).toBe("s2");

    act(() => handle.space!.setActive(null));
    expect(localStorage.getItem(KEY)).toBeNull();
  });

  it("opens on the stored space, and never draws the page with another first", async () => {
    localStorage.setItem(KEY, "s1");
    open();

    await shown("active: s1, spaces: 2");
    expect(new Set(seen)).toEqual(new Set(["s1"]));
  });

  it("falls back to All when the stored space no longer exists", async () => {
    localStorage.setItem(KEY, "gone");
    open();

    await shown("active: all, spaces: 2");
    expect(localStorage.getItem(KEY)).toBeNull();
  });

  it("goes back to All when the active space is deleted", async () => {
    localStorage.setItem(KEY, "s1");
    open();
    await shown("active: s1, spaces: 2");

    vi.mocked(api.getSpaces).mockResolvedValue([HOME]);
    await act(() => handle.space!.refresh());
    expect(screen.getByText("active: all, spaces: 1")).toBeTruthy();
  });

  it("notices a space deleted in another tab when the window gets focus", async () => {
    localStorage.setItem(KEY, "s1");
    open();
    await shown("active: s1, spaces: 2");

    vi.mocked(api.getSpaces).mockResolvedValue([]);
    act(() => void window.dispatchEvent(new Event("focus")));
    await shown("active: all, spaces: 0");
  });

  it("shows everything when the spaces cannot be loaded, and keeps the choice for later", async () => {
    localStorage.setItem(KEY, "s1");
    vi.mocked(api.getSpaces).mockRejectedValue(new Error("HTTP 503"));
    open();

    await shown("active: all, spaces: 0");
    expect(localStorage.getItem(KEY)).toBe("s1");
  });

  it("keeps the spaces it has when a later look fails", async () => {
    open();
    await shown("active: all, spaces: 2");
    vi.mocked(api.getSpaces).mockRejectedValue(new Error("HTTP 503"));
    await act(() => handle.space!.refresh());

    expect(screen.getByText("active: all, spaces: 2")).toBeTruthy();
  });

  it("reports a session that ended", async () => {
    vi.mocked(api.getSpaces).mockRejectedValue(new api.UnauthorizedError());
    const onAuthError = open();

    await waitFor(() => expect(onAuthError).toHaveBeenCalled());
  });
});

it("is All, with no request, on a page outside the provider", () => {
  render(<Page />);

  expect(screen.getByText("active: all, spaces: 0")).toBeTruthy();
  expect(api.getSpaces).not.toHaveBeenCalled();
});
