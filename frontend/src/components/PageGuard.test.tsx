import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { PageGuard } from "./PageGuard";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

it("shows the page, and a way on instead of a white screen when it fails", () => {
  vi.spyOn(console, "error").mockImplementation(() => {});
  const Broken = () => {
    throw new Error("secret detail");
  };
  const { rerender } = render(<PageGuard>Fine</PageGuard>);
  expect(screen.getByText("Fine")).toBeTruthy();

  rerender(<PageGuard><Broken /></PageGuard>);
  expect(screen.getByRole("alert").textContent).toContain("What you saved is safe");
  expect(screen.getByRole("button", { name: "Reload" })).toBeTruthy();
  expect(document.body.textContent).not.toContain("secret detail");
});
