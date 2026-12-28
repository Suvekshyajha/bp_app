import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import { clearIdentity, getIdentity, setIdentity } from "./services/identity";

vi.mock("./pages/ChatPage", () => ({ ChatPage: () => <p>the chat page</p> }));
vi.mock("./pages/StudyPage", () => ({ StudyPage: () => <p>the study page</p> }));

const reply = { user_id: "u1", username: "Asha", spaces: [] };

beforeEach(() => {
  clearIdentity();
  vi.stubGlobal("fetch", vi.fn(async () => ({ ok: true, status: 200, json: async () => reply })));
});

afterEach(() => {
  cleanup();
  clearIdentity();
  vi.unstubAllGlobals();
});

async function logInFrom(path: string, state: unknown = null) {
  window.history.pushState(state, "", path);
  render(<App />);
  fireEvent.change(await screen.findByLabelText("Email address"), { target: { value: "asha@example.com" } });
  fireEvent.change(screen.getByLabelText("Password"), { target: { value: "correct-horse-battery" } });
  fireEvent.click(screen.getByRole("button", { name: /^Log in$/ }));
}

describe("where a login leads", () => {
  it("to the page that was asked for, with its address", async () => {
    await logInFrom("/study?docs=d1");

    expect(await screen.findByText("the study page")).toBeTruthy();
    expect(window.location.pathname + window.location.search).toBe("/study?docs=d1");
  });

  it("to the chat when no page was asked for", async () => {
    await logInFrom("/login");
    expect(await screen.findByText("the chat page")).toBeTruthy();
  });

  it.each(["//evil.example", "https://evil.example", "/\\evil.example"])("never to another site: %s", async (from) => {
    await logInFrom("/login", { usr: { from } });

    expect(await screen.findByText("the chat page")).toBeTruthy();
    expect(window.location.pathname).toBe("/chat");
  });
});

describe("after an administrator's reset", () => {
  it("changing the password does not bring back the reminder to confirm the address", async () => {
    const me = { user_id: "u1", username: "Asha", email: "asha@example.com", must_change_password: true, email_unverified: true, devices: [], events: [] };
    vi.stubGlobal("fetch", vi.fn(async (url: string) => ({
      ok: true, status: 200, json: async () => (url.endsWith("/change-password") ? { signed_out_other_devices: 0 } : me),
    })));
    setIdentity({ userId: "u1", displayName: "Asha", email: "asha@example.com" });
    window.history.pushState(null, "", "/account");
    render(<App />);

    await screen.findByLabelText("Current password");
    setIdentity({ ...getIdentity()!, emailUnverified: false }); // what the reminder writes once the link was opened

    for (const [label, value] of [["Current password", "temporary-one-1"], ["New password", "a-brand-new-phrase"], ["Repeat the new password", "a-brand-new-phrase"]]) {
      fireEvent.change(screen.getByLabelText(label), { target: { value } });
    }
    fireEvent.click(screen.getByRole("button", { name: "Change password" }));

    await waitFor(() => expect(getIdentity()?.mustChangePassword).toBe(false));
    expect(getIdentity()?.emailUnverified).toBe(false);
  });
});

describe("after deleting the account", () => {
  it("the login page says so, and nothing of the user stays in this browser", async () => {
    const me = { user_id: "u1", username: "Asha", email: "asha@example.com", devices: [], events: [] };
    vi.stubGlobal("fetch", vi.fn(async () => ({ ok: true, status: 200, json: async () => me })));
    setIdentity({ userId: "u1", displayName: "Asha", email: "asha@example.com" });
    window.localStorage.setItem("day2.selected.u1", "c1");
    window.localStorage.setItem("day2.selected.u2", "c2"); // someone else who uses this browser
    window.history.pushState(null, "", "/account");
    render(<App />);

    fireEvent.change(await screen.findByLabelText("Password of this account"), { target: { value: "correct-horse-battery" } });
    fireEvent.change(screen.getByLabelText("Type DELETE to confirm"), { target: { value: "DELETE" } });
    fireEvent.click(screen.getByRole("button", { name: "Delete my account" }));

    expect(await screen.findByText(/^Your account is deleted\./)).toBeTruthy();
    expect(screen.getByLabelText("Email address")).toBeTruthy();
    expect(getIdentity()).toBeNull();
    expect(window.localStorage.getItem("day2.selected.u1")).toBeNull();
    expect(window.localStorage.getItem("day2.selected.u2")).toBe("c2");
    window.localStorage.removeItem("day2.selected.u2");
  });
});
