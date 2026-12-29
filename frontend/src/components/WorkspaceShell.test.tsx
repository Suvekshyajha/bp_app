import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { clearIdentity, setIdentity } from "../services/identity";
import { WorkspaceShell } from "./WorkspaceShell";

afterEach(() => {
  cleanup();
  clearIdentity();
});

beforeEach(() => {
  clearIdentity();
  localStorage.removeItem("menuWide");
});

function show() {
  render(
    <MemoryRouter>
      <WorkspaceShell current="library" title="Library" displayName="Asha" onLogout={vi.fn()}>
        <p>content</p>
      </WorkspaceShell>
    </MemoryRouter>,
  );
}

const asha = { userId: "u1", displayName: "Asha", email: "asha@example.com" };

describe("the Usage link", () => {
  it("is shown to an administrator and leads to /usage", () => {
    setIdentity({ ...asha, isAdmin: true });
    show();
    expect(screen.queryByRole("link", { name: "Usage" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Admin" }));

    expect(screen.getByRole("link", { name: "Usage" }).getAttribute("href")).toBe("/usage");
    expect(screen.getByRole("link", { name: "System" }).getAttribute("href")).toBe("/system");
  });

  it("is not shown to anyone else", () => {
    setIdentity({ ...asha, isAdmin: false });
    show();
    expect(screen.queryByRole("button", { name: "Admin" })).toBeNull();

    cleanup();
    clearIdentity();
    setIdentity(asha);
    show();
    expect(screen.queryByRole("button", { name: "Admin" })).toBeNull();
  });
});

describe("the Insights link", () => {
  it("is shown to everyone and leads to /insights", () => {
    setIdentity({ ...asha, isAdmin: false });
    show();

    expect(screen.getByRole("link", { name: "Insights" }).getAttribute("href")).toBe("/insights");
  });
});

describe("the menu on a small screen", () => {
  it("takes the focus, closes with Esc and gives the focus back", () => {
    show();
    const opener = screen.getByRole("button", { name: "Open menu" });
    opener.focus();
    fireEvent.click(opener);

    const menu = document.querySelector(".sidebar-shell")!;
    expect(menu.classList.contains("is-open")).toBe(true);
    expect(menu.contains(document.activeElement)).toBe(true);
    expect(document.querySelector(".workspace-main")!.hasAttribute("inert")).toBe(true);

    fireEvent.keyDown(document, { key: "Escape" });
    expect(menu.classList.contains("is-open")).toBe(false);
    expect(document.activeElement).toBe(opener);
  });
});

describe("the menus of the strip", () => {
  const account = () => screen.getByRole("button", { name: "Asha, account and log out" });

  it("open and close with their button, Esc, a press elsewhere and Tab", () => {
    show();
    const settings = () => screen.queryByRole("link", { name: "Account settings" });

    fireEvent.click(account());
    expect(account().getAttribute("aria-expanded")).toBe("true");
    expect(settings()!.getAttribute("href")).toBe("/account");

    settings()!.focus();
    fireEvent.keyDown(settings()!, { key: "Escape" });
    expect(settings()).toBeNull();
    expect(document.activeElement).toBe(account());

    fireEvent.click(account());
    fireEvent.pointerDown(document.body);
    expect(settings()).toBeNull();

    fireEvent.click(account());
    fireEvent.blur(settings()!, { relatedTarget: screen.getByRole("link", { name: "Library" }) });
    expect(settings()).toBeNull();
  });

  it("close first with Esc, before the phone's menu around them", () => {
    show();
    fireEvent.click(screen.getByRole("button", { name: "Open menu" }));
    fireEvent.click(account());
    const shell = document.querySelector(".sidebar-shell")!;

    fireEvent.keyDown(account(), { key: "Escape" });
    expect(screen.queryByRole("link", { name: "Account settings" })).toBeNull();
    expect(shell.classList.contains("is-open")).toBe(true);

    fireEvent.keyDown(account(), { key: "Escape" });
    expect(shell.classList.contains("is-open")).toBe(false);
  });
});

describe("the widened strip", () => {
  it("shows the administrator's pages without a menu, and is remembered", () => {
    setIdentity({ ...asha, isAdmin: true });
    show();
    fireEvent.click(screen.getByRole("button", { name: "Expand the menu" }));
    expect(screen.getByRole("link", { name: "Quality" }).getAttribute("href")).toBe("/quality");
    expect(screen.queryByRole("button", { name: "Admin" })).toBeNull();

    cleanup();
    show();
    fireEvent.click(screen.getByRole("button", { name: "Collapse the menu" }));
    expect(screen.queryByRole("link", { name: "Quality" })).toBeNull();
  });

  it("stays a strip where the window has no room", () => {
    localStorage.setItem("menuWide", "true");
    vi.stubGlobal("matchMedia", () => ({ matches: false }));
    show();
    expect(screen.queryByRole("button", { name: /the menu$/ })).toBeNull();
    expect(document.querySelector(".side-rail.is-wide")).toBeNull();
    vi.unstubAllGlobals();
  });
});
