import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { LoginPage } from "./LoginPage";

afterEach(cleanup);

// The page opens on "sign up"; "Log in" switches it
const goToLogin = () => fireEvent.click(screen.getByRole("button", { name: "Log in" }));

describe("the Forgot password link on the login page", () => {
  it("is shown on the log in form and leads to the page that asks for an e-mail", () => {
    render(<MemoryRouter><LoginPage onAuthenticated={() => undefined} /></MemoryRouter>);
    goToLogin();

    expect(screen.getByRole("link", { name: "Forgot your password?" }).getAttribute("href")).toBe("/forgot-password");
  });

  it("is not shown when creating an account", () => {
    render(<MemoryRouter><LoginPage onAuthenticated={() => undefined} /></MemoryRouter>);

    expect(screen.queryByRole("link", { name: "Forgot your password?" })).toBeNull();
  });
});

describe("what the login keeps about the account", () => {
  afterEach(() => vi.unstubAllGlobals());

  async function logIn(reply: Record<string, unknown>, ok = true) {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok, json: async () => reply }));
    const onAuthenticated = vi.fn();
    render(<MemoryRouter><LoginPage onAuthenticated={onAuthenticated} /></MemoryRouter>);
    goToLogin();
    fireEvent.change(screen.getByLabelText("Email address"), { target: { value: "Asha@Example.com" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "correct-horse-battery" } });
    fireEvent.click(screen.getAllByRole("button", { name: /^Log in$/ }).at(-1)!);
    return onAuthenticated;
  }

  it("keeps the admin and must-change flags the server sent", async () => {
    const done = await logIn({ user_id: "u1", username: "Asha", is_admin: true, must_change_password: true });

    await waitFor(() => expect(done).toHaveBeenCalledTimes(1));
    expect(done.mock.calls[0][0]).toMatchObject({ userId: "u1", isAdmin: true, mustChangePassword: true });
  });

  it("treats a missing flag as false", async () => {
    const done = await logIn({ user_id: "u1", username: "Asha" });

    await waitFor(() => expect(done).toHaveBeenCalledTimes(1));
    expect(done.mock.calls[0][0]).toMatchObject({ isAdmin: false, mustChangePassword: false });
  });

  it("shows why a blocked account was refused", async () => {
    await logIn({ detail: "This account is blocked." }, false);

    expect((await screen.findByRole("alert")).textContent).toBe("This account is blocked.");
  });
});
