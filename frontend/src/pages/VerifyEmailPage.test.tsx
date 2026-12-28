import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import * as api from "../api";
import { VerifyBanner } from "../components/VerifyBanner";
import { clearIdentity, getIdentity, setIdentity } from "../services/identity";
import { VerifyEmailPage } from "./VerifyEmailPage";

vi.mock("../api", async (original) => ({
  ...(await original<typeof import("../api")>()),
  verifyEmail: vi.fn(),
  resendVerification: vi.fn(),
  getMe: vi.fn(),
}));

const TOKEN = "Ab3_-xYz9QwErTyUiOpAsDfGhJkLzXcVbNm012345678";
const ME = { user_id: "u1", username: "Asha", email: "asha@example.com" };

function open(hash: string) {
  window.history.replaceState(null, "", "/verify-email" + hash);
  render(<MemoryRouter><VerifyEmailPage /></MemoryRouter>);
}

beforeEach(() => {
  vi.mocked(api.verifyEmail).mockReset().mockResolvedValue("Your email address is confirmed.");
  vi.mocked(api.resendVerification).mockReset().mockResolvedValue("We have sent a new link.");
  vi.mocked(api.getMe).mockReset().mockResolvedValue({ ...ME, email_unverified: true });
});

afterEach(() => {
  cleanup();
  clearIdentity();
  window.history.replaceState(null, "", "/");
});

describe("the page of the confirmation link", () => {
  it("spends the link only when the button is pressed, and takes it out of the address", async () => {
    open("#token=" + TOKEN);

    expect(window.location.hash).toBe("");
    expect(api.verifyEmail).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Confirm my address" }));
    expect((await screen.findByRole("status")).textContent).toBe("Your email address is confirmed.");
    expect(api.verifyEmail).toHaveBeenCalledExactlyOnceWith(TOKEN);
    expect(screen.getByRole("link", { name: /Continue/ }).getAttribute("href")).toBe("/chat");
  });

  it("says why a used link does not work", async () => {
    vi.mocked(api.verifyEmail).mockRejectedValue(new Error("This link is not valid or has expired."));
    open("#token=" + TOKEN);
    fireEvent.click(screen.getByRole("button", { name: "Confirm my address" }));

    expect((await screen.findByRole("alert")).textContent).toMatch(/expired/);
  });

  it("without a link offers no button", () => {
    open("");

    expect(screen.getByRole("alert")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Confirm/ })).toBeNull();
  });
});

describe("the reminder on every page", () => {
  const identity = { userId: "u1", displayName: "Asha", email: "asha@example.com" };

  it("is not there for a confirmed account, and asks the server nothing", () => {
    setIdentity(identity);
    const { container } = render(<VerifyBanner />);

    expect(container.childElementCount).toBe(0);
    expect(api.getMe).not.toHaveBeenCalled();
  });

  it("names the address and sends a new link", async () => {
    setIdentity({ ...identity, emailUnverified: true });
    render(<VerifyBanner />);

    expect(screen.getByText(/asha@example\.com/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Send a new link" }));
    await waitFor(() => expect(screen.getByRole("status").textContent).toBe("We have sent a new link."));
  });

  it("goes away when the link was opened somewhere else", async () => {
    setIdentity({ ...identity, emailUnverified: true });
    render(<VerifyBanner />);
    await waitFor(() => expect(api.getMe).toHaveBeenCalledOnce());

    vi.mocked(api.getMe).mockResolvedValue({ ...ME, email_unverified: false });
    fireEvent.focus(window);

    await waitFor(() => expect(screen.queryByText(/Confirm your email address/)).toBeNull());
    expect(getIdentity()?.emailUnverified).toBe(false);
  });
});
