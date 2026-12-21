import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import * as api from "../api";
import { clearIdentity, getIdentity, setIdentity } from "../services/identity";
import { ResetPasswordPage } from "./ResetPasswordPage";

vi.mock("../api", async (original) => ({
  ...(await original<typeof import("../api")>()),
  resetPassword: vi.fn(),
}));

const TOKEN = "Ab3_-xYz9QwErTyUiOpAsDfGhJkLzXcVbNm012345678";
const NEW = "a-brand-new-passphrase-7";

function openWith(hash: string) {
  window.history.replaceState(null, "", "/reset-password" + hash);
  return render(<MemoryRouter><ResetPasswordPage /></MemoryRouter>);
}

const type = (name: string, value: string) => fireEvent.change(screen.getByLabelText(name), { target: { value } });
const submit = () => screen.getByRole("button", { name: /^(Change password|Saving…)$/ }) as HTMLButtonElement;
const fill = (next = NEW, confirm = NEW) => {
  type("New password", next);
  type("Repeat the new password", confirm);
};

beforeEach(() => {
  vi.mocked(api.resetPassword).mockReset().mockResolvedValue("Password changed. You can log in with it now.");
  clearIdentity();
});

afterEach(() => {
  cleanup();
  clearIdentity();
  window.history.replaceState(null, "", "/");
});

describe("the reset password page", () => {
  it("takes the secret out of the address bar as soon as it has read it", () => {
    openWith("#token=" + TOKEN);

    expect(window.location.hash).toBe("");
    expect(window.location.href).not.toContain(TOKEN);
    expect(screen.getByLabelText("New password")).toBeTruthy();
  });

  it("without a usable link says what to do and offers a new one", () => {
    openWith("");

    expect(screen.getByRole("alert").textContent).toMatch(/needs the link from your e-mail/);
    expect(screen.getByRole("link", { name: "Send me a new link" }).getAttribute("href")).toBe("/forgot-password");
    expect(screen.queryByLabelText("New password")).toBeNull();
  });

  it("refuses a made-up secret without asking the server", () => {
    openWith("#token=not-a-real-one");

    expect(screen.queryByLabelText("New password")).toBeNull();
    expect(api.resetPassword).not.toHaveBeenCalled();
  });

  it("checks the new password first and sends nothing when it is not good", () => {
    openWith("#token=" + TOKEN);

    fill("short", "short");
    fireEvent.click(submit());
    expect(screen.getByRole("alert").textContent).toMatch(/at least 8/);

    fill(NEW, NEW + "x");
    fireEvent.click(submit());
    expect(screen.getByRole("alert").textContent).toMatch(/do not match/);

    expect(api.resetPassword).not.toHaveBeenCalled();
  });

  it("sends the secret and the password once, shows saving, then a way to log in", async () => {
    let finish: (text: string) => void = () => undefined;
    vi.mocked(api.resetPassword).mockReturnValue(new Promise((resolve) => (finish = resolve)));
    openWith("#token=" + TOKEN);

    fill();
    fireEvent.click(submit());
    fireEvent.submit(submit().closest("form")!);

    expect(submit().disabled).toBe(true);
    expect(submit().getAttribute("aria-busy")).toBe("true");
    expect(api.resetPassword).toHaveBeenCalledTimes(1);
    expect(api.resetPassword).toHaveBeenCalledWith(TOKEN, NEW);

    finish("Password changed. You can log in with it now.");
    expect((await screen.findByRole("status")).textContent).toMatch(/Password changed/);
    expect(screen.getByRole("link", { name: "Log in" }).getAttribute("href")).toBe("/login");
    expect(screen.queryByLabelText("New password")).toBeNull();
  });

  it("forgets the old login of this browser, because every session ended on the server", async () => {
    setIdentity({ userId: "u1", displayName: "Asha", email: "asha@example.com" });
    openWith("#token=" + TOKEN);

    fill();
    fireEvent.click(submit());
    await screen.findByRole("status");

    expect(getIdentity()).toBeNull();
  });

  it("shows the server's reason, keeps what was typed, and offers a new link for an expired one", async () => {
    vi.mocked(api.resetPassword).mockRejectedValue(new Error("This link is not valid or has expired. Ask for a new one."));
    openWith("#token=" + TOKEN);

    fill();
    fireEvent.click(submit());

    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toMatch(/not valid or has expired/);
    expect(screen.getByRole("link", { name: "Ask for a new link" }).getAttribute("href")).toBe("/forgot-password");
    expect((screen.getByLabelText("New password") as HTMLInputElement).value).toBe(NEW);
    await waitFor(() => expect(submit().disabled).toBe(false));
  });

  it("does not offer a new link for a weak-password refusal, which the same link can still fix", async () => {
    vi.mocked(api.resetPassword).mockRejectedValue(new Error("That password is too common. Choose one that is harder to guess."));
    openWith("#token=" + TOKEN);

    fill("qwerty12345", "qwerty12345");
    fireEvent.click(submit());

    await screen.findByRole("alert");
    expect(screen.queryByRole("link", { name: "Ask for a new link" })).toBeNull();
  });

  it("hides the passwords until asked", () => {
    openWith("#token=" + TOKEN);

    expect((screen.getByLabelText("New password") as HTMLInputElement).type).toBe("password");
    fireEvent.click(screen.getByRole("button", { name: /Show passwords/ }));
    expect((screen.getByLabelText("New password") as HTMLInputElement).type).toBe("text");
  });
});
