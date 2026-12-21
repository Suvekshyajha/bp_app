import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import * as api from "../api";
import { ForgotPasswordPage } from "./ForgotPasswordPage";

vi.mock("../api", async (original) => ({
  ...(await original<typeof import("../api")>()),
  forgotPassword: vi.fn(),
}));

const ANSWER = "If an account exists for that address, we have sent a link to it. It works once, for a short time.";

const open = () => render(<MemoryRouter><ForgotPasswordPage /></MemoryRouter>);
const typeEmail = (value: string) => fireEvent.change(screen.getByLabelText("Email address"), { target: { value } });
const send = () => screen.getByRole("button", { name: /^(Send me a link|Sending…)$/ }) as HTMLButtonElement;

beforeEach(() => {
  vi.mocked(api.forgotPassword).mockReset().mockResolvedValue(ANSWER);
});
afterEach(cleanup);

describe("the forgot password page", () => {
  it("waits for an address, and goes back to the login page from a link", () => {
    open();

    expect(send().disabled).toBe(true);
    expect(screen.getByRole("link", { name: "Back to log in" }).getAttribute("href")).toBe("/login");
    typeEmail("  ");
    expect(send().disabled).toBe(true);
    typeEmail("alice@example.com");
    expect(send().disabled).toBe(false);
  });

  it("sends the trimmed address once and shows the server's wording, whatever the address", async () => {
    let finish: (text: string) => void = () => undefined;
    vi.mocked(api.forgotPassword).mockReturnValue(new Promise((resolve) => (finish = resolve)));
    open();

    typeEmail("  alice@example.com ");
    fireEvent.submit(send().closest("form")!);
    fireEvent.submit(send().closest("form")!);

    expect(send().textContent).toMatch(/Sending…/);
    expect(send().disabled).toBe(true);
    expect(api.forgotPassword).toHaveBeenCalledTimes(1);
    expect(api.forgotPassword).toHaveBeenCalledWith("alice@example.com");

    finish(ANSWER);
    expect((await screen.findByRole("status")).textContent).toBe(ANSWER);
    expect(screen.queryByLabelText("Email address")).toBeNull();
    expect(screen.getByText(/spam folder/)).toBeTruthy();
  });

  it("says the same words for an address that has no account (the page never knows)", async () => {
    open();
    typeEmail("nobody@example.com");
    fireEvent.click(send());

    expect((await screen.findByRole("status")).textContent).toBe(ANSWER);
  });

  it("shows why it failed, such as too many tries, and keeps the address for another try", async () => {
    vi.mocked(api.forgotPassword).mockRejectedValue(new Error("Too many reset requests from your network. Please wait 3600 seconds and try again."));
    open();
    typeEmail("alice@example.com");
    fireEvent.click(send());

    expect((await screen.findByRole("alert")).textContent).toMatch(/Too many reset requests/);
    await waitFor(() => expect(send().disabled).toBe(false));
    expect((screen.getByLabelText("Email address") as HTMLInputElement).value).toBe("alice@example.com");
  });

  it("shows the steps beside the form, the first one in progress", () => {
    open();

    const steps = screen.getAllByRole("listitem").filter((item) => item.classList.contains("auth-step"));
    expect(steps.map((item) => item.className.replace("auth-step auth-step--", ""))).toEqual(["current", "todo", "todo"]);
  });

  it("moves to the second step and a clear heading once the answer is in, and lets the person start again", async () => {
    open();
    typeEmail("alice@example.com");
    fireEvent.click(send());

    expect(await screen.findByRole("heading", { name: "Check your e-mail" })).toBeTruthy();
    const steps = screen.getAllByRole("listitem").filter((item) => item.classList.contains("auth-step"));
    expect(steps.map((item) => item.className.replace("auth-step auth-step--", ""))).toEqual(["done", "current", "todo"]);
    expect(screen.getByRole("link", { name: "Back to log in" }).getAttribute("href")).toBe("/login");

    fireEvent.click(screen.getByRole("button", { name: "Use a different address" }));

    expect(screen.getByRole("heading", { name: "Forgot your password?" })).toBeTruthy();
    expect((screen.getByLabelText("Email address") as HTMLInputElement).value).toBe("alice@example.com");
    expect(screen.queryByRole("status")).toBeNull();
  });
});
