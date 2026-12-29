import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import * as api from "../api";
import type { AdminUser } from "../types";
import { UsagePage } from "./UsagePage";

vi.mock("../api", async (original) => ({
  ...(await original<typeof import("../api")>()),
  getAdminUsers: vi.fn(),
  blockUser: vi.fn(),
  unblockUser: vi.fn(),
  resetUserPassword: vi.fn(),
  getInvites: vi.fn(),
  createInvite: vi.fn(),
  cancelInvite: vi.fn(),
}));

const person = (over: Partial<AdminUser>): AdminUser => ({
  id: "u", username: "Name", email: "x@example.com", isAdmin: false, isBlocked: false,
  mustChangePassword: false, messagesToday: 0, openSessions: 0, ...over,
});

const BOSS = person({ id: "boss", username: "Boss", email: "boss@example.com", isAdmin: true, openSessions: 1 });
const ALICE = person({ id: "alice", username: "Alice", email: "alice@example.com", messagesToday: 40, openSessions: 2 });
const BOB = person({ id: "bob", username: "Bob", email: "bob@example.com", isBlocked: true });

const listing = (...users: AdminUser[]) => ({ total: users.length, dailyLimit: 300, users });

function open(onLogout = vi.fn()) {
  render(
    <MemoryRouter initialEntries={["/usage"]}>
      <UsagePage displayName="Boss" onLogout={onLogout} />
    </MemoryRouter>,
  );
  return onLogout;
}

const rowOf = (email: string) => screen.getByText(email).closest("tr") as HTMLElement;

beforeEach(() => {
  vi.mocked(api.getAdminUsers).mockReset().mockResolvedValue(listing(BOSS, ALICE, BOB));
  vi.mocked(api.blockUser).mockReset().mockResolvedValue();
  vi.mocked(api.unblockUser).mockReset().mockResolvedValue();
  vi.mocked(api.getInvites).mockReset().mockResolvedValue([]);
  vi.mocked(api.createInvite).mockReset();
  vi.mocked(api.cancelInvite).mockReset().mockResolvedValue();
  vi.mocked(api.resetUserPassword).mockReset().mockResolvedValue("kfm3-p8xw-hz2c");
});

afterEach(cleanup);

describe("the Usage page", () => {
  it("shows each account with its numbers and status, blocked ones first", async () => {
    open();
    await screen.findByText("alice@example.com");

    expect(within(rowOf("alice@example.com")).getByText("40 of 300")).toBeTruthy();
    expect(within(rowOf("alice@example.com")).getByText("Active")).toBeTruthy();
    expect(within(rowOf("bob@example.com")).getByText("Blocked")).toBeTruthy();
    expect(screen.getByText(/3 of 3 accounts. Daily limit: 300/)).toBeTruthy();

    const emails = screen.getAllByText(/@example\.com$/).map((node) => node.textContent);
    expect(emails[0]).toBe("bob@example.com"); // blocked on top
  });

  it("says plainly that it shows numbers only", async () => {
    open();
    await screen.findByText("alice@example.com");

    expect(screen.getByText(/no message, document or journal entry is shown/)).toBeTruthy();
  });

  it("offers no action on an administrator", async () => {
    open();
    await screen.findByText("alice@example.com");

    const row = rowOf("boss@example.com");
    expect(within(row).queryByRole("button")).toBeNull();
    expect(within(row).getByText("Administrator")).toBeTruthy();
  });

  it("finds an account by what is typed", async () => {
    open();
    await screen.findByText("alice@example.com");

    fireEvent.change(screen.getByLabelText("Find an account"), { target: { value: "ALI" } });

    expect(screen.queryByText("bob@example.com")).toBeNull();
    expect(screen.getByText("alice@example.com")).toBeTruthy();
    expect(screen.getByText(/1 of 3 accounts/)).toBeTruthy();
  });

  it("asks before blocking, does nothing on Cancel, and blocks on confirm", async () => {
    open();
    await screen.findByText("alice@example.com");

    fireEvent.click(screen.getByRole("button", { name: "Block alice@example.com" }));
    expect(screen.getByRole("alertdialog").textContent).toMatch(/Block alice@example.com\?.*signed out at once/);
    expect(api.blockUser).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(api.blockUser).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Block alice@example.com" }));
    fireEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Block" }));

    await waitFor(() => expect(api.blockUser).toHaveBeenCalledWith("alice"));
    expect((await screen.findByRole("status")).textContent).toBe("alice@example.com is blocked.");
    expect(api.getAdminUsers).toHaveBeenCalledTimes(2); // the list was loaded again
  });

  it("unblocks a blocked account after asking", async () => {
    open();
    await screen.findByText("bob@example.com");

    fireEvent.click(screen.getByRole("button", { name: "Unblock bob@example.com" }));
    fireEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Unblock" }));

    await waitFor(() => expect(api.unblockUser).toHaveBeenCalledWith("bob"));
  });

  it("shows a reset password once, and it is gone after it is dismissed", async () => {
    open();
    await screen.findByText("alice@example.com");

    fireEvent.click(screen.getByRole("button", { name: "Reset password of alice@example.com" }));
    fireEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Reset password" }));

    const shown = await screen.findByLabelText("Temporary password");
    expect(within(shown).getByText("kfm3-p8xw-hz2c")).toBeTruthy();
    expect(shown.textContent).toMatch(/not shown again/);

    fireEvent.click(screen.getByRole("button", { name: "I have copied it" }));
    expect(screen.queryByText("kfm3-p8xw-hz2c")).toBeNull();
  });

  it("sends one request however often confirm is pressed", async () => {
    let finish: () => void = () => undefined;
    vi.mocked(api.blockUser).mockReturnValue(new Promise<void>((resolve) => (finish = resolve)));
    open();
    await screen.findByText("alice@example.com");

    fireEvent.click(screen.getByRole("button", { name: "Block alice@example.com" }));
    const confirm = within(screen.getByRole("alertdialog")).getByRole("button", { name: "Block" });
    fireEvent.click(confirm);
    fireEvent.click(confirm);

    expect(api.blockUser).toHaveBeenCalledTimes(1);
    finish();
    await screen.findByRole("status");
  });

  it("shows the server's reason when an action fails, and keeps the question open", async () => {
    vi.mocked(api.blockUser).mockRejectedValue(new Error("You cannot block your own account here."));
    open();
    await screen.findByText("alice@example.com");

    fireEvent.click(screen.getByRole("button", { name: "Block alice@example.com" }));
    fireEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Block" }));

    expect((await screen.findByRole("alert")).textContent).toBe("You cannot block your own account here.");
    expect(screen.getByRole("alertdialog")).toBeTruthy();
  });

  it("tells a non-administrator this page is not theirs", async () => {
    vi.mocked(api.getAdminUsers).mockRejectedValue(new api.NotFoundError());
    open();

    expect((await screen.findByRole("alert")).textContent).toMatch(/for administrators/);
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("goes to the login page when the session ended", async () => {
    vi.mocked(api.getAdminUsers).mockRejectedValue(new api.UnauthorizedError());
    const onLogout = open();

    await waitFor(() => expect(onLogout).toHaveBeenCalledTimes(1));
  });

  it("offers a retry when the list cannot be loaded", async () => {
    vi.mocked(api.getAdminUsers).mockRejectedValueOnce(new Error("HTTP 500"));
    open();

    fireEvent.click(await screen.findByRole("button", { name: "Retry" }));
    expect(await screen.findByText("alice@example.com")).toBeTruthy();
  });
});
