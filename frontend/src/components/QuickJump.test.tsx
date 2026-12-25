import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { clearIdentity, setIdentity } from "../services/identity";
import { QuickJump } from "./QuickJump";

beforeEach(clearIdentity);
afterEach(cleanup);

const Where = () => <p data-testid="where">{useLocation().pathname}</p>;
const show = (props: Parameters<typeof QuickJump>[0] = {}) => render(<MemoryRouter initialEntries={["/library"]}><QuickJump {...props} /><Where /></MemoryRouter>);
const where = () => screen.getByTestId("where").textContent;
const shortcut = () => fireEvent.keyDown(document.body, { key: "k", ctrlKey: true });
const names = () => screen.getAllByRole("option").map((option) => option.querySelector("strong")?.textContent);
const field = () => screen.getByRole("combobox");

it("opens with Ctrl+K, finds a page by what it is for, and goes there with Enter", () => {
  show();
  expect(shortcut()).toBe(false); // the browser's own shortcut is stopped
  expect(document.activeElement).toBe(field());

  fireEvent.change(field(), { target: { value: "mood" } });
  expect(names()).toEqual(["Journal"]);
  fireEvent.keyDown(field(), { key: "Enter" });

  expect(where()).toBe("/journal");
  expect(screen.queryByRole("dialog")).toBeNull();
});

it("moves with the arrow keys, round the ends", () => {
  show();
  fireEvent.click(screen.getByRole("button", { name: /Go to/ }));
  const chosen = () => screen.getByRole("option", { selected: true }).querySelector("strong")?.textContent;

  fireEvent.keyDown(field(), { key: "ArrowUp" });
  expect(chosen()).toBe("Account");
  fireEvent.keyDown(field(), { key: "ArrowDown" });
  expect(chosen()).toBe("New chat");
});

it("says so when nothing fits, and Enter does nothing", () => {
  show();
  shortcut();
  fireEvent.change(field(), { target: { value: "zzz" } });
  fireEvent.keyDown(field(), { key: "Enter" });

  expect(screen.getByRole("status").textContent).toMatch(/Nothing by that name/);
  expect(where()).toBe("/library");
});

it("stays when there is unsaved writing, and does not open while an answer is written", () => {
  show({ canLeave: () => false });
  shortcut();
  fireEvent.change(field(), { target: { value: "study" } });
  fireEvent.keyDown(field(), { key: "Enter" });
  expect(where()).toBe("/library");

  cleanup();
  show({ disabled: true });
  shortcut();
  expect(screen.queryByRole("dialog")).toBeNull();
});

it("starts a new chat through the chat page when it is open", () => {
  const onNewChat = vi.fn();
  show({ onNewChat });
  shortcut();
  fireEvent.keyDown(field(), { key: "Enter" });

  expect(onNewChat).toHaveBeenCalledOnce();
  expect(where()).toBe("/library");
});

it("offers the administrator's pages to an administrator only", () => {
  show();
  shortcut();
  expect(names()).not.toContain("System");

  cleanup();
  setIdentity({ userId: "u", displayName: "A", email: "a@example.com", isAdmin: true });
  show();
  shortcut();
  expect(names()).toContain("System");
});
