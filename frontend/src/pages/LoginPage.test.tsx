import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { LoginPage } from "./LoginPage";

afterEach(cleanup);

// The page opens on "log in"; this switches it
const goToSignup = () => fireEvent.click(screen.getByRole("button", { name: /sign up|create (an )?account/i }));

describe("the Forgot password link on the login page", () => {
  it("is shown on the log in form and leads to the page that asks for an e-mail", () => {
    render(<MemoryRouter><LoginPage onAuthenticated={() => undefined} /></MemoryRouter>);

    expect(screen.getByRole("link", { name: "Forgot your password?" }).getAttribute("href")).toBe("/forgot-password");
  });

  it("is not shown when creating an account", () => {
    render(<MemoryRouter><LoginPage onAuthenticated={() => undefined} /></MemoryRouter>);
    goToSignup();

    expect(screen.queryByRole("link", { name: "Forgot your password?" })).toBeNull();
  });
});

describe("what the login keeps about the account", () => {
  afterEach(() => vi.unstubAllGlobals());

  async function logIn(reply: Record<string, unknown>, ok = true) {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok, json: async () => reply }));
    const onAuthenticated = vi.fn();
    render(<MemoryRouter><LoginPage onAuthenticated={onAuthenticated} /></MemoryRouter>);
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

describe("the invite code on the signup form", () => {
  afterEach(() => vi.unstubAllGlobals());

  function open(options: () => Promise<unknown>) {
    const fetched = vi.fn<(url: string, init?: RequestInit) => Promise<unknown>>((url) =>
      url.endsWith("/api/signup-options")
        ? options()
        : Promise.resolve({ ok: true, json: async () => ({ user_id: "u1", username: "Asha" }) }),
    );
    vi.stubGlobal("fetch", fetched);
    render(<MemoryRouter><LoginPage onAuthenticated={() => undefined} /></MemoryRouter>);
    goToSignup();
    return fetched;
  }

  const says = (invite_required: boolean) => async () => ({ ok: true, json: async () => ({ invite_required }) });

  function signUp() {
    fireEvent.change(screen.getByLabelText("Your name"), { target: { value: "Asha" } });
    fireEvent.change(screen.getByLabelText("Email address"), { target: { value: "asha@example.com" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "correct-horse-battery" } });
    fireEvent.click(screen.getByRole("button", { name: /Create account/ }));
  }

  const sentBody = (fetched: ReturnType<typeof open>) => {
    const call = fetched.mock.calls.find(([url]) => url.endsWith("/api/signup"));
    return call && JSON.parse(String(call[1]?.body));
  };

  it("is asked for and sent when the server needs one", async () => {
    const fetched = open(says(true));
    const field = await screen.findByLabelText("Invite code");
    expect((field as HTMLInputElement).required).toBe(true);

    fireEvent.change(field, { target: { value: " maple-42 " } });
    signUp();

    await waitFor(() => expect(sentBody(fetched)).toMatchObject({ invite_code: "maple-42" }));
  });

  it("is not shown when signup is open", async () => {
    const fetched = open(says(false));
    await waitFor(() => expect(fetched).toHaveBeenCalled());
    signUp();

    await waitFor(() => expect(sentBody(fetched)).toBeTruthy());
    expect(sentBody(fetched)).not.toHaveProperty("invite_code");
    expect(screen.queryByLabelText(/Invite code/)).toBeNull();
  });

  it("is offered but not required when the server cannot be asked", async () => {
    open(() => Promise.reject(new Error("offline")));
    const field = await screen.findByLabelText("Invite code (if you have one)");

    expect((field as HTMLInputElement).required).toBe(false);
  });

  it("is never on the log in form", async () => {
    open(says(true));
    await screen.findByLabelText("Invite code");
    fireEvent.click(screen.getByRole("button", { name: "Log in" }));

    expect(screen.queryByLabelText(/Invite code/)).toBeNull();
  });
});
