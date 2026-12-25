// Small rules for the calendar, the streak and the mood chart. Days are
// YYYY-MM-DD strings in the user's own calendar (see journalText.localDate).

import type { JournalDay } from "../types";
import { localDate } from "./journalText";

export const MOODS: { value: number; emoji: string; label: string }[] = [
  { value: 1, emoji: "😞", label: "Very low" },
  { value: 2, emoji: "🙁", label: "Low" },
  { value: 3, emoji: "😐", label: "Okay" },
  { value: 4, emoji: "🙂", label: "Good" },
  { value: 5, emoji: "😄", label: "Great" },
];

// The mood nearest to an average such as 3.6. Halfway goes up, for every page alike.
export function moodFor(value: number | null | undefined) {
  if (!value) return null;
  return MOODS[Math.min(5, Math.max(1, Math.round(value))) - 1];
}

const parts = (day: string) => day.split("-").map(Number) as [number, number, number];

export function addDays(day: string, count: number): string {
  const [year, month, date] = parts(day);
  return localDate(new Date(year, month - 1, date + count));
}

export interface Month {
  year: number;
  month: number; // 0 to 11
}

export const monthOf = (day: string): Month => {
  const [year, month] = parts(day);
  return { year, month: month - 1 };
};

export function shiftMonth(shown: Month, by: number): Month {
  const moved = new Date(shown.year, shown.month + by, 1);
  return { year: moved.getFullYear(), month: moved.getMonth() };
}

export function monthBounds(shown: Month): { from: string; to: string } {
  return {
    from: localDate(new Date(shown.year, shown.month, 1)),
    to: localDate(new Date(shown.year, shown.month + 1, 0)),
  };
}

// Every day of the month, in order
export const monthDays = (shown: Month): string[] => monthGrid(shown).flat().filter((day) => day !== null);

// The month as weeks that start on Monday; days outside the month are null
export function monthGrid(shown: Month): (string | null)[][] {
  const first = new Date(shown.year, shown.month, 1);
  const length = new Date(shown.year, shown.month + 1, 0).getDate();
  const lead = (first.getDay() + 6) % 7;
  const cells: (string | null)[] = Array<string | null>(lead).fill(null);

  for (let date = 1; date <= length; date += 1) {
    cells.push(localDate(new Date(shown.year, shown.month, date)));
  }
  while (cells.length % 7 !== 0) cells.push(null);

  return Array.from({ length: cells.length / 7 }, (_, week) => cells.slice(week * 7, week * 7 + 7));
}

// Days in a row with an entry. The current run still counts while today is
// empty, so a day without writing never "breaks" it before the day is over.
export function streaks(days: ReadonlySet<string>, today: string): { current: number; longest: number } {
  let cursor = days.has(today) ? today : addDays(today, -1);
  let current = 0;

  while (days.has(cursor)) {
    current += 1;
    cursor = addDays(cursor, -1);
  }

  let longest = 0;
  let run = 0;
  let previous = "";

  for (const day of [...days].sort()) {
    run = previous && addDays(previous, 1) === day ? run + 1 : 1;
    longest = Math.max(longest, run);
    previous = day;
  }

  return { current, longest };
}

// The average mood over the days that gave one, or null
export function averageMood(days: JournalDay[]): number | null {
  const given = days.filter((d) => d.mood);
  if (given.length === 0) return null;
  return given.reduce((sum, d) => sum + (d.mood ?? 0), 0) / given.length;
}

// A calm sentence about the streak: never a scolding, never a loss
export function rhythmSentence(current: number, wroteToday: boolean): string {
  if (current >= 2) return `${current} days in a row. Lovely. Skipping a day is always fine.`;
  if (current === 1) return wroteToday ? "You wrote today." : "You wrote yesterday. Today is open whenever you like.";
  return "Write whenever you feel like it. There is no schedule.";
}
