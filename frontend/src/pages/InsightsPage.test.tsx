import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { InsightsPage } from "./InsightsPage";

// The loading itself is tested with the hook; here the page only needs something to ask
vi.mock("./useInsightsData", () => ({
  useInsightsData: () => ({
    lists: { status: "loading" }, records: { status: "loading" }, days: { status: "loading" }, budgets: { status: "loading" },
  }),
}));

const open = (now: Date) => {
  vi.useFakeTimers({ now, toFake: ["Date"] });
  return render(<MemoryRouter><InsightsPage displayName="Asha" onLogout={vi.fn()} /></MemoryRouter>);
};

const month = () => screen.getByTestId("insights-month").textContent;

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("the Insights page", () => {
  it("shows the page title and five cards", () => {
    open(new Date(2026, 11, 21, 12));

    expect(screen.getByRole("heading", { level: 1, name: "Insights" })).toBeTruthy();
    for (const name of ["Spending", "Budgets", "Training and journaling", "Mood and habits", "Habits, measures and reading"]) {
      expect(screen.getByRole("heading", { level: 2, name })).toBeTruthy();
    }
  });

  it("starts on the current month and cannot go past it", () => {
    open(new Date(2026, 11, 21, 12));

    expect(month()).toBe("December 2026");
    expect((screen.getByRole("button", { name: "Next month" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.queryByRole("button", { name: "This month" })).toBeNull();
  });

  it("Previous month goes back, and January goes back to December of the year before", () => {
    open(new Date(2026, 0, 15, 12));

    fireEvent.click(screen.getByRole("button", { name: "Previous month" }));

    expect(month()).toBe("December 2025");
    expect((screen.getByRole("button", { name: "Next month" }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("Next month goes forward again, and December goes on to January", () => {
    open(new Date(2026, 0, 15, 12));
    fireEvent.click(screen.getByRole("button", { name: "Previous month" }));
    fireEvent.click(screen.getByRole("button", { name: "Previous month" }));
    expect(month()).toBe("November 2025");

    fireEvent.click(screen.getByRole("button", { name: "Next month" }));
    fireEvent.click(screen.getByRole("button", { name: "Next month" }));

    expect(month()).toBe("January 2026");
  });

  it("This month returns to the current month, and is offered only when away from it", () => {
    open(new Date(2026, 11, 21, 12));
    fireEvent.click(screen.getByRole("button", { name: "Previous month" }));

    fireEvent.click(screen.getByRole("button", { name: "This month" }));

    expect(month()).toBe("December 2026");
    expect(screen.queryByRole("button", { name: "This month" })).toBeNull();
  });
});
