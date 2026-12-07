import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ExpenseRecord } from "../types";
import { readableDate } from "../services/journalText";
import { WorkoutOverview } from "./WorkoutOverview";

afterEach(cleanup);

let n = 0;
const rec = (entryDate: string, more: Partial<ExpenseRecord> = {}): ExpenseRecord => ({
  id: "r" + n++, amount: "0", unit: "", category: "bench press", entryDate, ...more,
});

const TODAY = "2026-12-10"; // a Thursday

function show(records: ExpenseRecord[] | null, more: Partial<Parameters<typeof WorkoutOverview>[0]> = {}) {
  const onGoal = vi.fn();
  render(<WorkoutOverview records={records} capped={false} today={TODAY} since="2026-01-01" goal={3} onGoal={onGoal} onPickDay={vi.fn()} {...more} />);
  return onGoal;
}

describe("WorkoutOverview", () => {
  it("says it is loading until the records arrive", () => {
    show(null);

    expect(screen.getByText("Loading…")).toBeTruthy();
  });

  it("an empty list invites a first workout, with no schedule", () => {
    show([]);

    expect(screen.getByText("Log a workout whenever you like. There is no schedule.")).toBeTruthy();
    expect(screen.getByText("No workouts this month yet.")).toBeTruthy();
    expect(screen.queryByLabelText("Personal bests")).toBeNull();
  });

  it("shows the day streak and the longest run, gently", () => {
    show([rec("2026-12-08"), rec("2026-12-09"), rec("2026-12-10"), rec("2026-11-02"), rec("2026-11-03"), rec("2026-11-04"), rec("2026-11-05")]);

    expect(screen.getByText("3 days in a row. Rest days are part of training.")).toBeTruthy();
    expect(screen.getByText("Longest run so far: 4 days.")).toBeTruthy();
  });

  it("an empty day today does not break the run", () => {
    show([rec("2026-12-08"), rec("2026-12-09")]);

    expect(screen.getByText("2 days in a row. Rest days are part of training.")).toBeTruthy();
  });

  it("counts the weeks in a row that reached the weekly goal", () => {
    show([
      rec("2026-11-30"), rec("2026-12-01"), rec("2026-12-03"), // last week: 3 days
      rec("2026-12-07"), rec("2026-12-08"), rec("2026-12-09"), // this week: 3 days
    ]);

    expect(screen.getByText("2 weeks in a row with 3 or more workout days.")).toBeTruthy();
  });

  it("a week still short of the goal never reads as a lost streak", () => {
    show([rec("2026-12-07")], { goal: 3 });

    expect(screen.getByText("This week: 1 of 3 workout days.")).toBeTruthy();
    expect(screen.queryByText(/lost|broke|missed/i)).toBeNull();
  });

  it("changing the weekly goal tells the page", () => {
    const onGoal = show([rec("2026-12-07")]);

    fireEvent.change(screen.getByLabelText("Weekly goal (days)"), { target: { value: "5" } });

    expect(onGoal).toHaveBeenCalledWith(5);
  });

  it("the calendar marks the days trained, and days without a workout are ordinary tiles", () => {
    show([rec("2026-12-02"), rec("2026-12-02", { category: "squat" }), rec("2026-12-09")]);

    const calendar = screen.getByRole("group", { name: /Calendar, December 2026/ });
    const marked = within(calendar).getAllByRole("button", { name: /2 workouts|1 workout/ });

    expect(marked).toHaveLength(2);
    expect((within(calendar).getByRole("button", { name: readableDate("2026-12-02") + ", 2 workouts" }) as HTMLButtonElement).disabled).toBe(false);
    expect((within(calendar).getByRole("button", { name: readableDate("2026-12-05") }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("clicking a day with workouts hands that day to the page, and days without are not clickable", () => {
    const onPickDay = vi.fn();
    show([rec("2026-12-02")], { onPickDay });

    fireEvent.click(screen.getByRole("button", { name: readableDate("2026-12-02") + ", 1 workout" }));

    expect(onPickDay).toHaveBeenCalledWith("2026-12-02");
    fireEvent.click(screen.getByRole("button", { name: readableDate("2026-12-05") }));
    expect(onPickDay).toHaveBeenCalledTimes(1);
  });

  it("moves between months, and stops at the first month with data", () => {
    show([rec("2026-12-09"), rec("2026-11-20")], { since: "2026-11-01" });

    expect(screen.getByRole("group", { name: /Calendar, December 2026/ })).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Previous month" }));

    expect(screen.getByRole("group", { name: /Calendar, November 2026/ })).toBeTruthy();
    expect((screen.getByRole("button", { name: "Previous month" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText("1 workout on 1 day.")).toBeTruthy();
  });

  it("summarises the month: days, workouts, minutes, sets and distance per unit", () => {
    show([
      rec("2026-12-01", { sets: 3, reps: 10, weight: "40", weightUnit: "kg", minutes: 20 }),
      rec("2026-12-01", { category: "squat", sets: 4, minutes: 15 }),
      rec("2026-12-03", { category: "ran", amount: "5.5", unit: "km", minutes: 30 }),
      rec("2026-11-30", { minutes: 99 }),
    ]);

    const month = screen.getByRole("heading", { name: "This month" }).parentElement as HTMLElement;

    expect(within(month).getByText("3 workouts on 2 days.")).toBeTruthy();
    expect(within(month).getByText("65 min")).toBeTruthy();
    expect(within(month).getByText("7 sets")).toBeTruthy();
    expect(within(month).getByText("5.5 km")).toBeTruthy();
  });

  it("lists the personal bests of each exercise", () => {
    show([
      rec("2026-12-01", { sets: 3, reps: 10, weight: "40", weightUnit: "kg" }),
      rec("2026-12-08", { sets: 3, reps: 8, weight: "45.5", weightUnit: "kg" }),
      rec("2026-12-03", { category: "ran", amount: "8", unit: "km" }),
    ]);

    const bests = screen.getByLabelText("Personal bests");

    expect(within(bests).getByText("bench press")).toBeTruthy();
    expect(within(bests).getByText("45.5 kg (3 x 8)")).toBeTruthy();
    expect(within(bests).getByText("8 km")).toBeTruthy();
  });

  it("says when only the newest records were read", () => {
    show([rec("2026-12-09")], { capped: true });

    expect(screen.getByText(/Based on your newest records/)).toBeTruthy();
  });
});
