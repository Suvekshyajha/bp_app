import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import * as api from "../api";
import { DeleteAccount } from "./DeleteAccount";

vi.mock("../api", async (original) => ({ ...(await original<typeof import("../api")>()), deleteAccount: vi.fn() }));

const button = () => screen.getByRole("button") as HTMLButtonElement;
const fill = (password: string, word: string) => {
  fireEvent.change(screen.getByLabelText("Password of this account"), { target: { value: password } });
  fireEvent.change(screen.getByLabelText("Type DELETE to confirm"), { target: { value: word } });
};

function open() {
  const onLogout = vi.fn();
  const onDeleted = vi.fn();
  render(<DeleteAccount onLogout={onLogout} onDeleted={onDeleted} />);
  return { onLogout, onDeleted };
}

beforeEach(() => {
  vi.mocked(api.deleteAccount).mockReset();
});
afterEach(cleanup);

it("does nothing until the password and the exact word are there", () => {
  open();
  for (const [password, word] of [["", ""], ["secret", ""], ["", "DELETE"], ["secret", "delete"], ["secret", "DELET"]]) {
    fill(password, word);
    expect(button().disabled).toBe(true);
    fireEvent.submit(button().form!); // Enter in a field
  }
  expect(api.deleteAccount).not.toHaveBeenCalled();
});

it("deletes once and says so to the page", async () => {
  vi.mocked(api.deleteAccount).mockResolvedValue(undefined);
  const { onDeleted, onLogout } = open();
  fill("secret", "DELETE");
  fireEvent.submit(button().form!);
  fireEvent.submit(button().form!);

  await waitFor(() => expect(onDeleted).toHaveBeenCalledOnce());
  expect(api.deleteAccount).toHaveBeenCalledExactlyOnceWith("secret");
  expect(onLogout).not.toHaveBeenCalled();
});

it("shows why it was refused, and the account stays", async () => {
  vi.mocked(api.deleteAccount).mockRejectedValue(new Error("Your password is not right."));
  const { onDeleted } = open();
  fill("wrong", "DELETE");
  fireEvent.submit(button().form!);

  expect((await screen.findByRole("alert")).textContent).toBe("Your password is not right.");
  expect(onDeleted).not.toHaveBeenCalled();
});
