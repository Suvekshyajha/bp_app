import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes, createMemoryRouter, RouterProvider } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import * as api from "../api";
import { clearIdentity, setIdentity } from "../services/identity";
import { AccountPage } from "./AccountPage";

vi.mock("../api", async (original) => ({
  ...(await original<typeof import("../api")>()),
  changePassword: vi.fn(),
}));

const OLD = "correct-horse-battery";
const NEW = "a-brand-new-passphrase-7";

function open(onLogout = vi.fn()) {
  const view = render(
    <MemoryRouter initialEntries={["/account"]}>
      <AccountPage displayName="Asha" onLogout={onLogout} />
    </MemoryRouter>,
  );
  return { onLogout, view };
}

const field = (name: string) => screen.getByLabelText(name) as HTMLInputElement;
const type = (name: string, value: string) => fireEvent.change(field(name), { target: { value } });
const submit = () => screen.getByRole("button", { name: /^(Change password|Saving…)$/ }) as HTMLButtonElement;

function fillAll(current = OLD, next = NEW, confirm = NEW) {
  type("Current password", current);
  type("New password", next);
  type("Repeat the new password", confirm);
}

beforeEach(() => {
  vi.mocked(api.changePassword).mockReset();
});

afterEach(() => {
  cleanup();
  clearIdentity();
});

describe("the account page", () => {
  it("is titled, and the button waits until all three boxes have something", () => {
    open();

    expect(screen.getByRole("heading", { name: "Account settings", level: 1 })).toBeTruthy();
    expect(submit().disabled).toBe(true);

    type("Current password", OLD);
    type("New password", NEW);
    expect(submit().disabled).toBe(true);

    type("Repeat the new password", NEW);
    expect(submit().disabled).toBe(false);
  });

  it("shows whose account it is, ticks off the rules while typing, and logs out", () => {
    setIdentity({ userId: "u1", displayName: "Asha", email: "asha@example.com" });
    const { onLogout } = open();
    const met = () => within(screen.getByRole("list", { name: "Password requirements" })).getAllByRole("listitem").map((rule) => /\(done\)/.test(rule.textContent ?? ""));

    expect(within(screen.getByRole("region", { name: "Your details" })).getByText("asha@example.com")).toBeTruthy();
    expect(met()).toEqual([false, false, false]);
    fillAll(OLD, OLD, NEW);
    expect(met()).toEqual([true, false, false]);
    fillAll();
    expect(met()).toEqual([true, true, true]);

    expect(screen.getByRole("link", { name: "Forgot your current password?" }).getAttribute("href")).toBe("/forgot-password");
    fireEvent.click(screen.getByRole("button", { name: "Log out of this browser" }));
    expect(onLogout).toHaveBeenCalledOnce();
  });

  it("keeps the passwords hidden until asked, and hides them again", () => {
    open();

    expect(field("New password").type).toBe("password");

    fireEvent.click(screen.getByRole("button", { name: /Show passwords/ }));
    expect(field("New password").type).toBe("text");
    expect(field("Current password").type).toBe("text");

    fireEvent.click(screen.getByRole("button", { name: /Hide passwords/ }));
    expect(field("New password").type).toBe("password");
  });

  it("asks the browser to save the new password and not to fill the old one back", () => {
    open();

    expect(field("Current password").autocomplete).toBe("current-password");
    expect(field("New password").autocomplete).toBe("new-password");
    expect(field("Repeat the new password").autocomplete).toBe("new-password");
  });

  it("sends nothing and says why when the new password is not good", () => {
    open();

    fillAll(OLD, "short", "short");
    fireEvent.click(submit());
    expect(screen.getByRole("alert").textContent).toMatch(/at least 8/);

    fillAll(OLD, NEW, NEW + "x");
    fireEvent.click(submit());
    expect(screen.getByRole("alert").textContent).toMatch(/do not match/);

    fillAll(OLD, OLD, OLD);
    fireEvent.click(submit());
    expect(screen.getByRole("alert").textContent).toMatch(/different/);

    expect(api.changePassword).not.toHaveBeenCalled();
  });

  it("shows a saving state while it waits, and sends once however often it is pressed", async () => {
    let finish: (value: { signedOutDevices: number }) => void = () => undefined;
    vi.mocked(api.changePassword).mockReturnValue(new Promise((resolve) => (finish = resolve)));
    open();

    fillAll();
    fireEvent.click(submit());
    fireEvent.submit(screen.getByRole("form", { name: "Change password" }));
    fireEvent.click(submit());

    const busy = await screen.findByRole("button", { name: "Saving…" });
    expect((busy as HTMLButtonElement).disabled).toBe(true);
    expect(busy.getAttribute("aria-busy")).toBe("true");
    expect(field("New password").disabled).toBe(true);
    expect(api.changePassword).toHaveBeenCalledTimes(1);
    expect(api.changePassword).toHaveBeenCalledWith(OLD, NEW);

    finish({ signedOutDevices: 1 });
    await screen.findByText(/Password changed/);
  });

  it("says it worked, how many devices were signed out, and empties the boxes", async () => {
    vi.mocked(api.changePassword).mockResolvedValue({ signedOutDevices: 2 });
    open();

    fillAll();
    fireEvent.click(submit());

    const status = await screen.findByRole("status");
    expect(status.textContent).toBe("Password changed. Your 2 other devices were signed out.");
    expect(field("Current password").value).toBe("");
    expect(field("New password").value).toBe("");
    expect(field("Repeat the new password").value).toBe("");
    expect(screen.queryByRole("alert")).toBeNull();
    expect(submit().disabled).toBe(true); // empty again: nothing to send by accident
  });

  it("shows the server's reason and keeps what was typed so it can be corrected", async () => {
    vi.mocked(api.changePassword).mockRejectedValue(new Error("Your current password is not right."));
    open();

    fillAll();
    fireEvent.click(submit());

    expect((await screen.findByRole("alert")).textContent).toBe("Your current password is not right.");
    expect(field("Current password").value).toBe(OLD);
    expect(field("New password").value).toBe(NEW);
    expect(screen.queryByRole("status")).toBeNull();
    expect(submit().disabled).toBe(false); // it can be tried again
  });

  it("clears an old error or success when the user tries again", async () => {
    vi.mocked(api.changePassword)
      .mockRejectedValueOnce(new Error("Your current password is not right."))
      .mockResolvedValueOnce({ signedOutDevices: 0 });
    open();

    fillAll();
    fireEvent.click(submit());
    await screen.findByRole("alert");

    fireEvent.click(submit());
    await screen.findByRole("status");
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("goes to the login page when the session has ended", async () => {
    vi.mocked(api.changePassword).mockRejectedValue(new api.UnauthorizedError());
    const { onLogout } = open();

    fillAll();
    fireEvent.click(submit());

    await waitFor(() => expect(onLogout).toHaveBeenCalledTimes(1));
  });

  it("never puts a password into the page address or the visible text", async () => {
    vi.mocked(api.changePassword).mockResolvedValue({ signedOutDevices: 0 });
    open();

    fillAll();
    fireEvent.click(submit());
    await screen.findByRole("status");

    expect(window.location.href).not.toContain(NEW);
    expect(document.body.textContent).not.toContain(NEW);
    expect(document.body.textContent).not.toContain(OLD);
  });
});

describe("the account page is an address, so Back and Forward work", () => {
  it("is reached from the chat, goes Back to the chat and Forward again", async () => {
    const router = createMemoryRouter(
      [
        { path: "/chat", element: <p>the chat</p> },
        { path: "/account", element: <AccountPage displayName="Asha" onLogout={vi.fn()} /> },
      ],
      { initialEntries: ["/chat"] },
    );
    render(<RouterProvider router={router} />);

    await router.navigate("/account");
    expect(await screen.findByRole("heading", { name: "Account settings", level: 1 })).toBeTruthy();

    await router.navigate(-1);
    expect(await screen.findByText("the chat")).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "Account settings" })).toBeNull();

    await router.navigate(1);
    expect(await screen.findByRole("heading", { name: "Account settings", level: 1 })).toBeTruthy();
  });

  it("links back to the chat and shows the account link as the current page", () => {
    render(
      <MemoryRouter initialEntries={["/account"]}>
        <Routes>
          <Route path="/account" element={<AccountPage displayName="Asha" onLogout={vi.fn()} />} />
        </Routes>
      </MemoryRouter>,
    );

    expect(screen.getByRole("link", { name: "Chat" }).getAttribute("href")).toBe("/chat");
    fireEvent.click(screen.getByRole("button", { name: /account and log out$/ }));
    expect(screen.getByRole("link", { name: "Account settings" }).getAttribute("aria-current")).toBe("page");
  });
});

describe("the account page after an administrator's reset", () => {
  it("says why it is the only page, and tells the app once the password is changed", async () => {
    vi.mocked(api.changePassword).mockResolvedValue({ signedOutDevices: 0 });
    const onChanged = vi.fn();
    render(
      <MemoryRouter initialEntries={["/account"]}>
        <AccountPage displayName="Asha" onLogout={vi.fn()} forced onChanged={onChanged} />
      </MemoryRouter>,
    );

    expect(screen.getByText(/An administrator reset your password/).textContent).toMatch(/temporary password/);

    fillAll("temp-pass-1234", NEW, NEW);
    fireEvent.click(submit());

    await waitFor(() => expect(onChanged).toHaveBeenCalledTimes(1));
    expect(api.changePassword).toHaveBeenCalledWith("temp-pass-1234", NEW);
  });

  it("does not call it when the change failed, and shows no banner normally", async () => {
    vi.mocked(api.changePassword).mockRejectedValue(new Error("Your current password is not right."));
    const onChanged = vi.fn();
    render(
      <MemoryRouter initialEntries={["/account"]}>
        <AccountPage displayName="Asha" onLogout={vi.fn()} onChanged={onChanged} />
      </MemoryRouter>,
    );

    expect(screen.queryByText(/An administrator reset your password/)).toBeNull();

    fillAll();
    fireEvent.click(submit());
    await screen.findByRole("alert");

    expect(onChanged).not.toHaveBeenCalled();
  });
});
