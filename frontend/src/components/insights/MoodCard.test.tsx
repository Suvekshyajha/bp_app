import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { shortDay } from "../../services/insightsPeriod";
import type { JournalDay } from "../../types";
import { MoodCard } from "./MoodCard";

const date = (n: number) => `2026-12-${String(n).padStart(2, "0")}`;
const day = (n: number, mood: number): JournalDay => ({ date: date(n), count: 1, mood });
const range = (from: number, to: number, mood: number) => Array.from({ length: to - from + 1 }, (_, i) => day(from + i, mood));
const show = (days: JournalDay[], training: number[] | null = null) =>
  render(<MoodCard days={days} trainingDays={training && new Set(training.map(date))} />);

afterEach(cleanup);

describe("the mood card", () => {
  it("shows one mark per week, on its scale of 5, and names a week with too few days", () => {
    show([day(7, 2), day(8, 4), day(14, 5), day(21, 4), day(22, 5)]);

    expect(screen.getAllByRole("listitem").map((item) => item.getAttribute("aria-label"))).toEqual([
      `Week of ${shortDay(date(7))}: 3.0 of 5, from 2 days`, `Week of ${shortDay(date(14))}: too few days`, `Week of ${shortDay(date(21))}: 4.5 of 5, from 2 days`,
    ]);
  });

  it("says when the chart starts while there is one week only", () => {
    show([day(7, 2), day(8, 4)]);

    expect(screen.getByText(/The chart starts after two weeks/)).toBeTruthy();
  });

  it("compares training days with the others when the difference is clear, and never says because", () => {
    show([...range(1, 4, 4), ...range(5, 14, 3)], [1, 2, 3, 4]);

    expect(screen.getByText("Your mood tends to be better on days you train: 4.0 against 3.0.")).toBeTruthy();
    expect(document.body.textContent).not.toMatch(/because|makes you|due to/i);
  });

  it("says nothing about training when the difference is small, or the days are few", () => {
    show([...range(1, 4, 3), ...range(5, 14, 3)], [1, 2, 3, 4]);
    expect(screen.queryByText(/days you train/)).toBeNull();

    cleanup();
    show([...range(1, 4, 5), ...range(5, 9, 3)], [1, 2, 3, 4]);
    expect(screen.queryByText(/days you train/)).toBeNull();
  });

  it("names the best and the lowest weekday when they differ clearly", () => {
    show([...[7, 14, 21].map((n) => day(n, 2)), ...[5, 12, 19].map((n) => day(n, 5))]);

    expect(screen.getByText("Saturday tends to be your best day (5.0) and Monday your lowest (2.0).")).toBeTruthy();
  });
});
