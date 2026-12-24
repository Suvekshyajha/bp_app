import { describe, expect, it } from "vitest";
import type { JournalDay } from "../types";
import { MIN_MOOD_DAYS, moodBetween, moodSplit, weekdayMood, weeklyMood } from "./insightsMood";

const date = (n: number) => `2026-12-${String(n).padStart(2, "0")}`;
const day = (n: number, mood: number | null, count = 1): JournalDay => ({ date: date(n), count, mood });
// Days 1 to `total`, each with `mood`
const run = (total: number, mood: number, from = 1) => Array.from({ length: total }, (_, i) => day(from + i, mood));

describe("moodSplit", () => {
  it("averages the mood on training days and on the other days, and counts them", () => {
    const days = [...run(4, 4), ...run(10, 3, 5)];

    expect(moodSplit(days, new Set([date(1), date(2), date(3), date(4)]))).toEqual({
      trained: 4, other: 3, trainedDays: 4, otherDays: 10, enough: true,
    });
  });

  it("is not enough with 13 days with a mood", () => {
    const days = [...run(4, 4), ...run(9, 3, 5)];

    const split = moodSplit(days, new Set([date(1), date(2), date(3), date(4)]));

    expect(split.trainedDays + split.otherDays).toBe(13);
    expect(split.enough).toBe(false);
    expect(MIN_MOOD_DAYS).toBe(14);
  });

  it("is not enough with only 2 training days, even with 14 days in all", () => {
    const split = moodSplit(run(14, 3), new Set([date(1), date(2)]));

    expect(split.enough).toBe(false);
    expect(split.trainedDays).toBe(2);
  });

  it("is not enough with only 2 other days", () => {
    const split = moodSplit(run(14, 3), new Set(Array.from({ length: 12 }, (_, i) => date(i + 1))));

    expect(split.enough).toBe(false);
    expect(split.otherDays).toBe(2);
  });

  it("ignores days with no mood, or a mood of 0", () => {
    const days = [...run(4, 4), day(20, null), day(21, 0), ...run(10, 3, 5)];

    const split = moodSplit(days, new Set([date(1), date(20), date(21)]));

    expect(split.trainedDays).toBe(1);
    expect(split.trained).toBe(4);
    expect(split.otherDays).toBe(13);
  });

  it("gives null for a side with no days", () => {
    expect(moodSplit(run(5, 3), new Set())).toMatchObject({ trained: null, other: 3, trainedDays: 0, enough: false });
    expect(moodSplit([], new Set())).toMatchObject({ trained: null, other: null, trainedDays: 0, otherDays: 0, enough: false });
  });

  it("counts a training day with no journal entry for nothing", () => {
    const split = moodSplit(run(14, 3), new Set([date(30)]));

    expect(split.trainedDays).toBe(0);
  });
});

describe("weekdayMood", () => {
  // 7, 14, 21 December 2026 are Mondays; 5, 12, 19 are Saturdays; 6, 13 are Sundays
  const mondays = [7, 14, 21].map((n) => day(n, 2));
  const saturdays = [5, 12, 19].map((n) => day(n, 5));
  const sundays = [6, 13].map((n) => day(n, 4));

  it("finds the best and the lowest weekday, Monday counted as 0", () => {
    expect(weekdayMood([...mondays, ...saturdays])).toEqual({
      best: { weekday: 5, mood: 5 }, lowest: { weekday: 0, mood: 2 },
    });
  });

  it("leaves out a weekday with fewer than 3 days", () => {
    const result = weekdayMood([...mondays, ...saturdays, ...sundays]);

    expect(result.best?.weekday).toBe(5);
    expect(result.lowest?.weekday).toBe(0); // Sunday has 2 days only, so it cannot be either
  });

  it("needs at least two weekdays with enough days", () => {
    expect(weekdayMood(mondays)).toEqual({ best: null, lowest: null });
    expect(weekdayMood([...mondays.slice(0, 2), ...saturdays.slice(0, 2)])).toEqual({ best: null, lowest: null });
  });

  it("says nothing when every weekday is the same", () => {
    expect(weekdayMood([...[7, 14, 21].map((n) => day(n, 4)), ...[5, 12, 19].map((n) => day(n, 4))])).toEqual({ best: null, lowest: null });
  });

  it("goes to the earlier weekday on a tie", () => {
    const tuesdays = [1, 8, 15].map((n) => day(n, 5)); // 1, 8, 15 December 2026 are Tuesdays
    const result = weekdayMood([...mondays, ...tuesdays, ...saturdays]);

    expect(result.best).toEqual({ weekday: 1, mood: 5 }); // Tuesday before Saturday
  });

  it("averages exactly, with no mood at all counted as nothing", () => {
    const days = [day(7, 5), day(14, 4), day(21, 4), day(28, null), ...[5, 12, 19].map((n) => day(n, 2))];

    const result = weekdayMood(days);

    expect(result.best?.mood).toBeCloseTo(13 / 3, 10);
    expect(result.best?.weekday).toBe(0);
  });
});

describe("moodBetween", () => {
  it("averages the days that gave a mood, between two days", () => {
    expect(moodBetween([day(1, 5), day(2, 2), day(3, null), day(4, 4), day(9, 1)], date(2), date(4))).toEqual({ mood: 3, days: 2 });
    expect(moodBetween([], date(1), date(4))).toEqual({ mood: null, days: 0 });
  });
});

describe("weeklyMood", () => {
  it("averages each week from Monday, and keeps a week with too few days as a gap", () => {
    // 7, 14 and 21 December 2026 are Mondays
    expect(weeklyMood([day(7, 2), day(13, 4), day(14, 5), day(21, 4), day(22, 5), day(28, 1)])).toEqual([
      { week: date(7), mood: 3, days: 2 }, { week: date(14), mood: null, days: 1 }, { week: date(21), mood: 4.5, days: 2 },
    ]);
  });

  it("is empty when no week has enough days", () => {
    expect(weeklyMood([day(1, 3), day(8, 3)])).toEqual([]);
  });
});
