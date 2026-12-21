import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { Load, RecordsWindow } from "../../pages/useInsightsData";
import type { ExpenseRecord, JournalDay, TrackerList } from "../../types";
import { MoodCard } from "./MoodCard";

const DEC = { year: 2026, month: 11 };
const date = (n: number) => `2026-12-${String(n).padStart(2, "0")}`;
const day = (n: number, mood: number | null): JournalDay => ({ date: date(n), count: 1, mood });

const WORKOUT_LIST: TrackerList = { id: "w1", name: "Workouts", kind: "workout", isDefault: false, count: 0, checklist: false };
const SPENDING_LIST: TrackerList = { id: "s1", name: "Expenses", kind: "spending", isDefault: true, count: 0, checklist: false };
const lists = (...data: TrackerList[]): Load<TrackerList[]> => ({ status: "ready", data });
const records = (items: ExpenseRecord[]): Load<RecordsWindow> => ({ status: "ready", data: { items, capped: false, from: "2026-10-03", to: "2026-12-31" } });
const trained = (n: number): ExpenseRecord => ({ id: "t" + n, amount: "5", unit: "km", category: "run", entryDate: date(n), listId: "w1" });
const ready = (data: JournalDay[]): Load<JournalDay[]> => ({ status: "ready", data });
const show = (l: Load<TrackerList[]>, r: Load<RecordsWindow>, d: Load<JournalDay[]>) =>
  render(<MoodCard lists={l} records={r} days={d} month={DEC} />);

// 4 training days at mood 4, 10 other days at mood 3 (Mondays and Saturdays differ for the weekday line)
const ENOUGH = [...[1, 2, 3, 4].map((n) => day(n, 4)), ...[5, 6, 7, 8, 9, 10, 11, 12, 13, 14].map((n) => day(n, 3))];
const TRAINED = [1, 2, 3, 4].map(trained);

afterEach(cleanup);

describe("the mood card", () => {
  it("shows a quiet placeholder while the journal loads", () => {
    show(lists(WORKOUT_LIST), records([]), { status: "loading" });

    expect(screen.getByText("Loading mood…")).toBeTruthy();
  });

  it("says when the journal could not be loaded", () => {
    show(lists(WORKOUT_LIST), records([]), { status: "error" });

    expect(screen.getByRole("alert").textContent).toBe("Mood could not be loaded.");
  });

  it("compares training days with other days, once there are enough days, and says tends to", () => {
    show(lists(WORKOUT_LIST), records(TRAINED), ready(ENOUGH));

    expect(screen.getByText("On days you trained, your mood tends to be 4.0; on other days 3.0.")).toBeTruthy();
    expect(document.body.textContent).not.toMatch(/because|cause|makes you|due to/i);
  });

  it("says how many days it still needs when there are too few", () => {
    show(lists(WORKOUT_LIST), records(TRAINED), ready(ENOUGH.slice(0, 9)));

    expect(screen.getByText("Not enough days with a mood yet: 9 of 14 so far.")).toBeTruthy();
    expect(screen.queryByText(/tends to be/)).toBeNull();
  });

  it("says training days are too few to compare when the total is enough but one side is not", () => {
    show(lists(WORKOUT_LIST), records([trained(1)]), ready(ENOUGH));

    expect(screen.getByText("Not enough training days with a mood yet to compare: it needs 3 on each side.")).toBeTruthy();
  });

  it("with no workout list, shows no training comparison and says where to start one", () => {
    show(lists(SPENDING_LIST), records([]), ready(ENOUGH));

    expect(screen.queryByText(/On days you trained/)).toBeNull();
    expect(screen.getByText("Add a workout list in the Tracker to compare training days with your mood.")).toBeTruthy();
  });

  it("a record in a spending list is never training", () => {
    show(lists(SPENDING_LIST, WORKOUT_LIST), records([{ ...trained(1), listId: "s1" }]), ready(ENOUGH));

    expect(screen.queryByText(/tends to be 4\.0/)).toBeNull();
  });

  it("names the best and the lowest weekday when there are enough days of each", () => {
    // Mondays 7, 14, 21 mood 2; Saturdays 5, 12, 19 mood 5
    const days = [...[7, 14, 21].map((n) => day(n, 2)), ...[5, 12, 19].map((n) => day(n, 5))];

    show(lists(WORKOUT_LIST), records([]), ready(days));

    expect(screen.getByText("Your best weekday tends to be Saturday (5.0) and your lowest Monday (2.0).")).toBeTruthy();
  });

  it("shows no weekday line when no weekday has 3 days", () => {
    show(lists(WORKOUT_LIST), records([]), ready([day(1, 3), day(2, 4)]));

    expect(screen.queryByText(/best weekday/)).toBeNull();
  });

  it("when training could not be loaded, says so and keeps the weekday line", () => {
    const days = [...[7, 14, 21].map((n) => day(n, 2)), ...[5, 12, 19].map((n) => day(n, 5))];

    show({ status: "error" }, records([]), ready(days));

    expect(screen.getByRole("alert").textContent).toBe("Training could not be loaded.");
    expect(screen.getByText(/best weekday/)).toBeTruthy();
  });

  it("says which days it looked at", () => {
    show(lists(WORKOUT_LIST), records(TRAINED), ready(ENOUGH));

    expect(screen.getByText("Looks at the 90 days up to the end of December 2026.")).toBeTruthy();
  });
});
