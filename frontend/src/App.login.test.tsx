import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import { clearIdentity } from "./services/identity";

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
