import { describe, expect, it } from "vitest";
import type { ExpenseRecord, JournalDay } from "../types";
import { activityDays, trainingRows } from "./insightsActivity";
import { periodOf } from "./insightsPeriod";

const DEC = { year: 2026, month: 11 };
const WORKOUT = new Set(["w1"]);

let n = 0;
const rec = (entryDate: string, listId = "w1"): ExpenseRecord => ({ id: "r" + ++n, amount: "5", unit: "km", category: "run", entryDate, listId });
const day = (date: string, count = 1, mood: number | null = null): JournalDay => ({ date, count, mood });

describe("activityDays", () => {
  it("has one entry per day of the month, in order", () => {
    const days = activityDays([], WORKOUT, [], DEC);

    expect(days).toHaveLength(31);
    expect(days[0].day).toBe("2026-12-01");
    expect(days[30].day).toBe("2026-12-31");
    expect(days.every((d) => !d.trained && !d.wrote)).toBe(true);
  });

  it("marks a day trained only from a record in a workout list", () => {
    const days = activityDays([rec("2026-12-02"), rec("2026-12-09", "s1"), rec("2026-12-10", "")], WORKOUT, [], DEC);

    expect(days.filter((d) => d.trained).map((d) => d.day)).toEqual(["2026-12-02"]);
  });

  it("marks a day spent from the money it is given, and not from a price of 0", () => {
    const days = activityDays([], WORKOUT, [], DEC, [rec("2026-12-03", "s1"), { ...rec("2026-12-04", "s1"), amount: "0" }, rec("2026-11-03", "s1")]);

    expect(days.filter((d) => d.spent).map((d) => d.day)).toEqual(["2026-12-03"]);
  });

  it("marks a day written when the journal has entries that day", () => {
    const days = activityDays([], WORKOUT, [day("2026-12-05", 2), day("2026-12-06", 0)], DEC);

    expect(days.filter((d) => d.wrote).map((d) => d.day)).toEqual(["2026-12-05"]);
  });

  it("ignores records and journal days from other months", () => {
    const days = activityDays([rec("2026-11-30"), rec("2027-01-01")], WORKOUT, [day("2026-11-30"), day("2027-01-01")], DEC);

    expect(days.some((d) => d.trained || d.wrote)).toBe(false);
  });

  it("marks both on a day with a workout and an entry", () => {
    const days = activityDays([rec("2026-12-05")], WORKOUT, [day("2026-12-05")], DEC);

    expect(days[4]).toEqual({ day: "2026-12-05", spent: false, trained: true, wrote: true });
  });

  it("knows how long each month is", () => {
    expect(activityDays([], WORKOUT, [], { year: 2027, month: 1 })).toHaveLength(28);
    expect(activityDays([], WORKOUT, [], { year: 2028, month: 1 })).toHaveLength(29);
    expect(activityDays([], WORKOUT, [], { year: 2026, month: 3 })).toHaveLength(30);
  });

  it("counts two workouts on one day as one training day", () => {
    const days = activityDays([rec("2026-12-02"), rec("2026-12-02")], WORKOUT, [], DEC);

    expect(days.filter((d) => d.trained)).toHaveLength(1);
  });
});

describe("trainingRows", () => {
  it("counts days for each exercise, joins its spellings and leaves out other lists and other months", () => {
    const push = (entryDate: string) => ({ ...rec(entryDate), category: "Push ups" });
    const rows = trainingRows(
      [rec("2026-12-02"), rec("2026-12-02"), rec("2026-12-05"), { ...rec("2026-12-09"), category: "Run" }, push("2026-12-04"), rec("2026-11-30"), rec("2026-12-06", "s1")],
      WORKOUT, periodOf(DEC, "2026-12-24"),
    );

    expect(rows.map((row) => [row.exercise.toLowerCase(), row.days, row.entries.length])).toEqual([["run", 3, 4], ["push ups", 1, 1]]);
    expect(rows[0].entries[0].entryDate).toBe("2026-12-09");
  });
});
