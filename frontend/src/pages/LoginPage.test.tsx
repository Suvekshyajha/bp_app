import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { LoginPage } from "./LoginPage";

afterEach(cleanup);

// The page opens on "sign up"; "Log in" switches it
const goToLogin = () => fireEvent.click(screen.getByRole("button", { name: "Log in" }));

describe("the login page note about a forgotten password", () => {
  it("is shown on the log in form, with what to do", () => {
    render(<LoginPage onAuthenticated={() => undefined} />);
    goToLogin();

    const note = screen.getByText(/Forgot your password\?/);
    expect(note.textContent).toMatch(/not available yet/);
    expect(note.textContent).toMatch(/Ask the person who runs this app/);
  });

  it("is not shown when creating an account", () => {
    render(<LoginPage onAuthenticated={() => undefined} />);

    expect(screen.queryByText(/Forgot your password\?/)).toBeNull();
  });
});

describe("what the login keeps about the account", () => {
  afterEach(() => vi.unstubAllGlobals());

  async function logIn(reply: Record<string, unknown>, ok = true) {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok, json: async () => reply }));
    const onAuthenticated = vi.fn();
    render(<LoginPage onAuthenticated={onAuthenticated} />);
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
