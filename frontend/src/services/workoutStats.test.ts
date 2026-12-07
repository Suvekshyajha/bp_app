import { describe, expect, it } from "vitest";
import type { ExpenseRecord } from "../types";
import {
  describeWorkout, monthSummary, personalBests, trainingDays, weekStart, weekStreak, workoutRhythm,
} from "./workoutStats";

let counter = 0;
const rec = (entryDate: string, more: Partial<ExpenseRecord> = {}): ExpenseRecord => ({
  id: "r" + counter++, amount: "0", unit: "", category: "bench press", entryDate, ...more,
});

describe("weekStart", () => {
  it("is the Monday of the week", () => {
    expect(weekStart("2026-12-10")).toBe("2026-12-07"); // Thursday
    expect(weekStart("2026-12-07")).toBe("2026-12-07"); // Monday
    expect(weekStart("2026-12-13")).toBe("2026-12-07"); // Sunday
    expect(weekStart("2026-01-01")).toBe("2025-12-29");
  });
});

describe("trainingDays", () => {
  it("is the set of days with a workout, once each", () => {
    expect([...trainingDays([rec("2026-12-01"), rec("2026-12-01"), rec("2026-12-03")])].sort()).toEqual(["2026-12-01", "2026-12-03"]);
  });
});

describe("weekStreak", () => {
  const week = (monday: string, count: number) => ["0", "1", "2", "3", "4", "5", "6"].slice(0, count).map((n) => {
    const [y, m, d] = monday.split("-").map(Number);
    const day = new Date(y, m - 1, d + Number(n));
    return `${day.getFullYear()}-${String(day.getMonth() + 1).padStart(2, "0")}-${String(day.getDate()).padStart(2, "0")}`;
  });

  it("counts the weeks in a row that reached the goal, this week included once it has", () => {
    const days = new Set([...week("2026-11-23", 3), ...week("2026-11-30", 3), ...week("2026-12-07", 3)]);

    expect(weekStreak(days, 3, "2026-12-10")).toEqual({ current: 3, longest: 3 });
  });

  it("a week still in progress does not break the run", () => {
    const days = new Set([...week("2026-11-23", 3), ...week("2026-11-30", 3), ...week("2026-12-07", 1)]);

    expect(weekStreak(days, 3, "2026-12-10")).toEqual({ current: 2, longest: 2 });
  });

  it("a missed week ends the run but keeps the longest", () => {
    const days = new Set([...week("2026-11-09", 3), ...week("2026-11-16", 3), ...week("2026-11-23", 3), ...week("2026-12-07", 3)]);

    expect(weekStreak(days, 3, "2026-12-10")).toEqual({ current: 1, longest: 3 });
  });

  it("a finished week below the goal is not counted", () => {
    expect(weekStreak(new Set(week("2026-11-30", 2)), 3, "2026-12-10")).toEqual({ current: 0, longest: 0 });
  });

  it("is zero with no workouts", () => {
    expect(weekStreak(new Set(), 3, "2026-12-10")).toEqual({ current: 0, longest: 0 });
  });
});

describe("workoutRhythm", () => {
  it("is calm: no scolding and no lost streak", () => {
    expect(workoutRhythm(3, true)).toBe("3 days in a row. Rest days are part of training.");
    expect(workoutRhythm(1, true)).toBe("You trained today.");
    expect(workoutRhythm(1, false)).toBe("You trained yesterday. Today is open whenever you like.");
    expect(workoutRhythm(0, false)).toBe("Log a workout whenever you like. There is no schedule.");
  });
});

describe("monthSummary", () => {
  it("adds up one month: days, workouts, minutes, sets and distance per unit", () => {
    const records = [
      rec("2026-12-01", { sets: 3, reps: 10, weight: "40", minutes: 20 }),
      rec("2026-12-01", { category: "squat", sets: 4, minutes: 15 }),
      rec("2026-12-03", { category: "ran", amount: "5.5", unit: "km", minutes: 30 }),
      rec("2026-12-09", { category: "ran", amount: "4.7", unit: "km" }),
      rec("2026-11-30", { sets: 9, minutes: 99 }), // another month
    ];

    expect(monthSummary(records, "2026-12")).toEqual({
      days: 3, workouts: 4, minutes: 65, sets: 7, distance: [{ unit: "km", total: "10.2" }],
    });
  });

  it("is all zero for a month with nothing", () => {
    expect(monthSummary([], "2026-12")).toEqual({ days: 0, workouts: 0, minutes: 0, sets: 0, distance: [] });
  });
});

describe("personalBests", () => {
  it("keeps the heaviest weight, the longest time and the longest distance per exercise", () => {
    const rows = personalBests([
      rec("2026-12-01", { sets: 3, reps: 10, weight: "40", weightUnit: "kg" }),
      rec("2026-12-08", { sets: 3, reps: 8, weight: "45.5", weightUnit: "kg" }),
      rec("2026-12-05", { weight: "30", weightUnit: "kg" }),
      rec("2026-12-02", { category: "plank", minutes: 2 }),
      rec("2026-12-04", { category: "plank", minutes: 3 }),
      rec("2026-12-03", { category: "ran", amount: "5", unit: "km" }),
      rec("2026-12-06", { category: "ran", amount: "8", unit: "km" }),
    ]);

    expect(rows).toEqual([
      { exercise: "bench press", kind: "weight", text: "45.5 kg (3 x 8)", day: "2026-12-08" },
      { exercise: "plank", kind: "time", text: "3 min", day: "2026-12-04" },
      { exercise: "ran", kind: "distance", text: "8 km", day: "2026-12-06" },
    ]);
  });

  it("keeps different weight units apart and shows a record with no unit", () => {
    const rows = personalBests([
      rec("2026-12-01", { weight: "100", weightUnit: "lb" }),
      rec("2026-12-02", { weight: "40", weightUnit: "kg" }),
      rec("2026-12-03", { category: "curl", weight: "10" }),
    ]);

    expect(rows.map((row) => row.text)).toEqual(["40 kg", "100 lb", "10"]);
  });

  it("the latest day wins a tie, and nothing gives nothing", () => {
    const rows = personalBests([rec("2026-12-01", { minutes: 20 }), rec("2026-12-09", { minutes: 20 })]);

    expect(rows[0].day).toBe("2026-12-09");
    expect(personalBests([rec("2026-12-01")])).toEqual([]);
    expect(personalBests([])).toEqual([]);
  });
});

describe("describeWorkout", () => {
  it("reads like a log line, with the distance first", () => {
    expect(describeWorkout(rec("2026-12-01", { sets: 3, reps: 10, weight: "40", weightUnit: "kg", minutes: 25 }))).toBe("3 x 10 at 40 kg, 25 min");
    expect(describeWorkout(rec("2026-12-01", { category: "ran", amount: "5", unit: "km", minutes: 28 }))).toBe("5 km, 28 min");
    expect(describeWorkout(rec("2026-12-01", { sets: 3 }))).toBe("3 sets");
    expect(describeWorkout(rec("2026-12-01", { reps: 12 }))).toBe("12 reps");
    expect(describeWorkout(rec("2026-12-01", { weight: "60" }))).toBe("at 60");
    expect(describeWorkout(rec("2026-12-01"))).toBe("");
  });
});
