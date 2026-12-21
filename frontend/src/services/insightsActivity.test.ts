import { describe, expect, it } from "vitest";
import type { ExpenseRecord, JournalDay } from "../types";
import { activityDays, activitySentence } from "./insightsActivity";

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

    expect(days[4]).toEqual({ day: "2026-12-05", trained: true, wrote: true });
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

describe("activitySentence", () => {
  const some = (trained: number, wrote: number) =>
    Array.from({ length: 31 }, (_, i) => ({ day: `2026-12-${String(i + 1).padStart(2, "0")}`, trained: i < trained, wrote: i < wrote }));

  it("says both counts", () => {
    expect(activitySentence(some(9, 14))).toBe("Trained on 9 days and wrote on 14 days.");
  });

  it("uses the singular for one day", () => {
    expect(activitySentence(some(1, 1))).toBe("Trained on 1 day and wrote on 1 day.");
  });

  it("is gentle when one of them is zero", () => {
    expect(activitySentence(some(0, 14))).toBe("No training recorded this month; wrote on 14 days.");
    expect(activitySentence(some(9, 0))).toBe("Trained on 9 days; no journal entries this month.");
  });

  it("says when there is nothing at all", () => {
    expect(activitySentence(some(0, 0))).toBe("No training or journaling recorded this month.");
  });
});
