import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import * as api from "./api";
import App from "./App";
import { clearIdentity, setIdentity } from "./services/identity";

vi.mock("./api", async (original) => ({
  ...(await original<typeof import("./api")>()),
  getMe: vi.fn(),
  getAdminUsers: vi.fn(),
  logoutRequest: vi.fn().mockResolvedValue(undefined),
}));

// The pages need a server of their own; this test is about which page is reached
vi.mock("./pages/ChatPage", () => ({ ChatPage: () => <p>the chat page</p> }));
vi.mock("./pages/LibraryPage", () => ({ LibraryPage: () => <p>the library page</p> }));
vi.mock("./pages/JournalPage", () => ({ JournalPage: () => <p>the journal page</p> }));
vi.mock("./pages/ExpensePage", () => ({ ExpensePage: () => <p>the tracker page</p> }));
vi.mock("./pages/UsagePage", () => ({ UsagePage: () => <p>the usage page</p> }));
vi.mock("./pages/SystemPage", () => ({ SystemPage: () => <p>the system page</p> }));
vi.mock("./pages/QualityPage", () => ({ QualityPage: () => <p>the quality page</p> }));
vi.mock("./pages/AccountPage", () => ({
  AccountPage: ({ forced }: { forced?: boolean }) => <p>{forced ? "the account page (forced)" : "the account page"}</p>,
}));

const ME = { user_id: "u1", username: "Asha", email: "asha@example.com" };

function openAt(path: string, me: Partial<api.MeResponse>, stored: Record<string, unknown> = {}) {
  setIdentity({ userId: "u1", displayName: "Asha", email: "asha@example.com", ...stored });
  vi.mocked(api.getMe).mockResolvedValue({ ...ME, ...me });
  window.history.pushState({}, "", path);
  render(<App />);
}

beforeEach(() => {
  clearIdentity();
  vi.mocked(api.getMe).mockReset();
});

afterEach(() => {
  cleanup();
  clearIdentity();
});

describe("which page is reached", () => {
  it("lets an administrator open the Usage page", async () => {
    openAt("/usage", { is_admin: true });

    expect(await screen.findByText("the usage page")).toBeTruthy();
  });

  it("sends anyone else from /usage back to the chat", async () => {
    openAt("/usage", { is_admin: false });

    expect(await screen.findByText("the chat page")).toBeTruthy();
    expect(screen.queryByText("the usage page")).toBeNull();
  });

  it("keeps the System page for administrators too", async () => {
    openAt("/system", { is_admin: true });
    expect(await screen.findByText("the system page")).toBeTruthy();

    cleanup();
    openAt("/system", { is_admin: false });
    expect(await screen.findByText("the chat page")).toBeTruthy();
  });

  it("sends an ordinary user from /quality to the chat", async () => {
    openAt("/quality", { is_admin: true });
    expect(await screen.findByText("the quality page")).toBeTruthy();

    cleanup();
    openAt("/quality", { is_admin: false });
    expect(await screen.findByText("the chat page")).toBeTruthy();
  });

  it("does not trust a stored admin flag: the server's answer decides", async () => {
    openAt("/usage", { is_admin: false }, { isAdmin: true });

    expect(await screen.findByText("the chat page")).toBeTruthy();
  });

  it("holds an account whose password was reset on the password page, whatever address is opened", async () => {
    for (const path of ["/chat", "/library", "/journal", "/expenses", "/usage", "/nowhere"]) {
      cleanup();
      openAt(path, { must_change_password: true, is_admin: true });

      expect(await screen.findByText("the account page (forced)")).toBeTruthy();
      expect(window.location.pathname).toBe("/account");
    }
  });

  it("an ordinary account sees the normal account page", async () => {
    openAt("/account", {});

    await waitFor(() => expect(screen.getByText("the account page")).toBeTruthy());
  });
});

describe("the pages for someone who cannot log in", () => {
  it("opens the forgot password page without a login", async () => {
    clearIdentity();
    window.history.pushState({}, "", "/forgot-password");
    render(<App />);

    expect(await screen.findByRole("heading", { name: "Forgot your password?" })).toBeTruthy();
    expect(api.getMe).not.toHaveBeenCalled();
  });

  it("opens the reset page without a login", async () => {
    clearIdentity();
    window.history.pushState({}, "", "/reset-password#token=Ab3_-xYz9QwErTyUiOpAsDfGhJkLzXcVbNm012345678");
    render(<App />);

    expect(await screen.findByRole("heading", { name: "Choose a new password" })).toBeTruthy();
  });

  it("opens the reset page without a login or a link too, and says the link is needed", async () => {
    clearIdentity();
    window.history.pushState({}, "", "/reset-password");
    render(<App />);

    expect(await screen.findByRole("heading", { name: "This link can't be used" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Send me a new link" }).getAttribute("href")).toBe("/forgot-password");
  });
});
