import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { clearIdentity, setIdentity } from "../services/identity";
import { WorkspaceShell } from "./WorkspaceShell";

afterEach(() => {
  cleanup();
  clearIdentity();
});

beforeEach(clearIdentity);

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

    expect(screen.getByRole("link", { name: "Usage" }).getAttribute("href")).toBe("/usage");
    expect(screen.getByRole("link", { name: "System" }).getAttribute("href")).toBe("/system");
  });

  it("is not shown to anyone else", () => {
    setIdentity({ ...asha, isAdmin: false });
    show();
    expect(screen.queryByRole("link", { name: "Usage" })).toBeNull();

    cleanup();
    clearIdentity();
    setIdentity(asha);
    show();
    expect(screen.queryByRole("link", { name: "Usage" })).toBeNull();
  });
});

describe("the Insights link", () => {
  it("is shown to everyone and leads to /insights", () => {
    setIdentity({ ...asha, isAdmin: false });
    show();

    expect(screen.getByRole("link", { name: "Insights" }).getAttribute("href")).toBe("/insights");
  });
});
