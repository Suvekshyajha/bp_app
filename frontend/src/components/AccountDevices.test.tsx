import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import * as api from "../api";
import { AccountDevices } from "./AccountDevices";

vi.mock("../api", async (original) => ({
  ...(await original<typeof import("../api")>()),
  getDevices: vi.fn(),
  getSecurityEvents: vi.fn(),
  endDevice: vi.fn(),
  endOtherDevices: vi.fn(),
}));

const at = "2026-12-28T10:00:00Z";
const laptop = { id: "a", device: "Chrome on Windows", signedIn: at, lastUsed: at, current: true };
const phone = { id: "b", device: "Safari on iPhone", signedIn: at, lastUsed: at, current: false };
const tablet = { id: "c", device: "Safari on iPad", signedIn: at, lastUsed: at, current: false };

beforeEach(() => {
  vi.mocked(api.getDevices).mockReset().mockResolvedValue([laptop, phone, tablet]);
  vi.mocked(api.getSecurityEvents).mockReset().mockResolvedValue([{ id: "e", kind: "new_device", device: "Safari on iPhone", at }]);
  vi.mocked(api.endDevice).mockReset().mockResolvedValue(undefined);
  vi.mocked(api.endOtherDevices).mockReset().mockResolvedValue(undefined);
});

afterEach(cleanup);

const open = (onLogout = vi.fn()) => {
  const view = render(<AccountDevices version={0} onLogout={onLogout} />);
  return { onLogout, view };
};

describe("the signed-in devices", () => {
  it("marks this device, which has no log out button of its own here", async () => {
    open();

    const own = (await screen.findByText("Chrome on Windows")).closest("li")!;
    expect(within(own).getByText("This device")).toBeTruthy();
    expect(within(own).queryByRole("button")).toBeNull();
    expect(screen.getAllByRole("button", { name: /^Log out Safari on/ })).toHaveLength(2);
  });

  it("logs one device out, says so and reads the list again", async () => {
    open();
    vi.mocked(api.getDevices).mockResolvedValue([laptop, tablet]);
    fireEvent.click(await screen.findByRole("button", { name: /^Log out Safari on iPhone/ }));

    expect(await screen.findByText("Safari on iPhone was logged out.")).toBeTruthy();
    expect(api.endDevice).toHaveBeenCalledExactlyOnceWith("b");
    await waitFor(() => expect(screen.queryByRole("button", { name: /^Log out Safari on iPhone/ })).toBeNull());
  });

  it("logs all others out at once", async () => {
    open();
    vi.mocked(api.getDevices).mockResolvedValue([laptop]);
    fireEvent.click(await screen.findByRole("button", { name: "Log out all other devices" }));

    expect(await screen.findByText("All other devices were logged out.")).toBeTruthy();
    await waitFor(() => expect(screen.queryByRole("button", { name: /Log out/ })).toBeNull());
  });

  it("does not claim it worked when it did not", async () => {
    vi.mocked(api.endDevice).mockRejectedValue(new api.NotFoundError());
    open();
    fireEvent.click(await screen.findByRole("button", { name: /^Log out Safari on iPhone/ }));

    expect(await screen.findByText(/did not work/)).toBeTruthy();
    expect(screen.queryByText(/was logged out/)).toBeNull();
  });

  it("goes to the login page when this session has ended", async () => {
    vi.mocked(api.getDevices).mockRejectedValue(new api.UnauthorizedError());
    const { onLogout } = open();
    await waitFor(() => expect(onLogout).toHaveBeenCalled());
  });
});

describe("the security history", () => {
  it("says what happened in plain words", async () => {
    open();
    expect(await screen.findByText("Logged in on a new device")).toBeTruthy();
  });

  it("says so when there is nothing, and when it could not be read", async () => {
    vi.mocked(api.getSecurityEvents).mockResolvedValue([]);
    open();
    expect(await screen.findByText(/Nothing yet/)).toBeTruthy();
    cleanup();

    vi.mocked(api.getSecurityEvents).mockRejectedValue(new Error("x"));
    open();
    expect(await screen.findByText(/history could not be loaded/)).toBeTruthy();
    expect(await screen.findByText("Chrome on Windows")).toBeTruthy();
  });
});
