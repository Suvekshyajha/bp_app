import { describe, expect, it } from "vitest";
import {
  addDays, averageMood, monthBounds, monthGrid, monthOf, moodFor, rhythmSentence, shiftMonth, streaks,
} from "./journalStats";

describe("days and months", () => {
  it("moves across month and year ends", () => {
    expect(addDays("2026-12-31", 1)).toBe("2027-01-01");
    expect(addDays("2026-03-01", -1)).toBe("2026-02-28");
    expect(shiftMonth({ year: 2026, month: 11 }, 1)).toEqual({ year: 2027, month: 0 });
    expect(shiftMonth({ year: 2026, month: 0 }, -1)).toEqual({ year: 2025, month: 11 });
    expect(monthOf("2026-03-15")).toEqual({ year: 2026, month: 2 });
  });

  it("knows the first and last day", () => {
    expect(monthBounds({ year: 2026, month: 1 })).toEqual({ from: "2026-02-01", to: "2026-02-28" });
    expect(monthBounds({ year: 2028, month: 1 }).to).toBe("2028-02-29");
  });

  it("lays a month out as Monday-first weeks", () => {
    const grid = monthGrid({ year: 2026, month: 10 }); // November 2026 starts on a Sunday

    expect(grid.every((week) => week.length === 7)).toBe(true);
    expect(grid[0].slice(0, 6)).toEqual([null, null, null, null, null, null]);
    expect(grid[0][6]).toBe("2026-11-01");
    expect(grid.flat().filter(Boolean)).toHaveLength(30);
    expect(grid.at(-1)?.filter(Boolean).at(-1)).toBe("2026-11-30");
  });
});

describe("streaks", () => {
  const set = (...days: string[]) => new Set(days);

  it("counts the days in a row up to today", () => {
    expect(streaks(set("2026-12-05", "2026-12-06", "2026-12-07"), "2026-12-07")).toEqual({ current: 3, longest: 3 });
  });

  it("keeps the run alive while today is still empty", () => {
    expect(streaks(set("2026-12-05", "2026-12-06"), "2026-12-07").current).toBe(2);
  });

  it("is zero after a missed day, and remembers the longest", () => {
    const found = streaks(set("2026-12-01", "2026-12-02", "2026-12-03", "2026-12-06"), "2026-12-08");

    expect(found).toEqual({ current: 0, longest: 3 });
  });

  it("has no streak without entries", () => {
    expect(streaks(set(), "2026-12-07")).toEqual({ current: 0, longest: 0 });
  });
});

describe("mood", () => {
  it("finds the nearest mood to an average", () => {
    expect(moodFor(3.6)?.label).toBe("Good");
    expect([1.5, 2.5, 3.5, 4.5].map((value) => moodFor(value)?.label)).toEqual(["Low", "Okay", "Good", "Great"]);
    expect(moodFor(null)).toBeNull();
    expect(moodFor(0)).toBeNull();
  });

  it("averages only the days that gave a mood", () => {
    const days = [
      { date: "2026-11-01", count: 1, mood: 4 },
      { date: "2026-11-02", count: 1, mood: null },
      { date: "2026-11-03", count: 2, mood: 2 },
    ];

    expect(averageMood(days)).toBe(3);
    expect(averageMood([{ date: "x", count: 1, mood: null }])).toBeNull();
  });

  it("speaks gently about the streak", () => {
    expect(rhythmSentence(3, true)).toContain("3 days in a row");
    expect(rhythmSentence(0, false)).toContain("no schedule");
    expect(rhythmSentence(1, false)).toContain("whenever you like");
    for (const n of [0, 1, 5]) expect(rhythmSentence(n, false).toLowerCase()).not.toMatch(/lost|broke|missed|failed/);
  });
});
