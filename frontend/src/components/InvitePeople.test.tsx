import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import * as api from "../api";
import { LoginPage } from "../pages/LoginPage";
import { setAsker } from "../services/confirm";
import { InvitePeople } from "./InvitePeople";

vi.mock("../api", async (original) => ({
  ...(await original<typeof import("../api")>()),
  getInvites: vi.fn(), createInvite: vi.fn(), cancelInvite: vi.fn(),
}));

const WAITING = { id: "i1", email: "bimal@example.com", expiresAt: "2027-01-05T10:00:00Z" };
const LINK = "https://app.example/signup#invite=abc&email=asha@example.com";

beforeEach(() => {
  vi.mocked(api.getInvites).mockReset().mockResolvedValue([WAITING]);
  vi.mocked(api.createInvite).mockReset().mockResolvedValue({ email: "asha@example.com", link: LINK });
  vi.mocked(api.cancelInvite).mockReset().mockResolvedValue();
});

afterEach(() => {
  cleanup();
  setAsker(null);
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/");
});

const make = () => {
  fireEvent.change(screen.getByLabelText("Email address to invite"), { target: { value: " asha@example.com " } });
  fireEvent.click(screen.getByRole("button", { name: "Make invite link" }));
};

it("makes a link, shows it and copies it", async () => {
  const writeText = vi.fn().mockResolvedValue(undefined);
  vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
  render(<InvitePeople onLogout={vi.fn()} />);
  make();

  expect(await screen.findByText(LINK)).toBeTruthy();
  expect(api.createInvite).toHaveBeenCalledWith("asha@example.com");
  fireEvent.click(screen.getByRole("button", { name: "Copy link" }));
  await screen.findByRole("button", { name: "Copied" });
  expect(writeText).toHaveBeenCalledWith(LINK);
});

it("says why an invite was refused", async () => {
  vi.mocked(api.createInvite).mockRejectedValue(new Error("This address already has an account."));
  render(<InvitePeople onLogout={vi.fn()} />);
  make();

  expect((await screen.findByRole("alert")).textContent).toBe("This address already has an account.");
});

it("cancels one only after a yes", async () => {
  const answer = vi.fn().mockResolvedValueOnce(false).mockResolvedValueOnce(true);
  setAsker(answer);
  render(<InvitePeople onLogout={vi.fn()} />);
  const button = await screen.findByRole("button", { name: "Cancel the invite for bimal@example.com" });

  fireEvent.click(button);
  await waitFor(() => expect(answer).toHaveBeenCalledTimes(1));
  expect(api.cancelInvite).not.toHaveBeenCalled();
  fireEvent.click(button);
  await waitFor(() => expect(api.cancelInvite).toHaveBeenCalledWith("i1"));
});

it("opens the sign-up form filled in, and takes the secret out of the address", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, json: async () => ({ invite_required: true }) }));
  window.history.replaceState(null, "", "/signup#invite=abc&email=asha@example.com");
  render(<MemoryRouter><LoginPage onAuthenticated={vi.fn()} /></MemoryRouter>);

  expect(((await screen.findByLabelText("Invite code")) as HTMLInputElement).value).toBe("abc");
  expect((screen.getByLabelText("Email address") as HTMLInputElement).value).toBe("asha@example.com");
  expect(window.location.hash).toBe("");
});
