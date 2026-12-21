import type { ExpenseRecord, JournalDay } from "../types";
import type { Month } from "./journalStats";

export interface ActivityDay {
  day: string; // YYYY-MM-DD
  trained: boolean; // a record in a workout list
  wrote: boolean; // at least one journal entry
}

const pad = (value: number) => String(value).padStart(2, "0");

// One entry per day of the month: whether the user trained and whether they wrote. Dates are compared as text.
export function activityDays(
  records: ExpenseRecord[],
  workoutListIds: ReadonlySet<string>,
  journalDays: JournalDay[],
  month: Month,
): ActivityDay[] {
  const key = `${month.year}-${pad(month.month + 1)}`;
  const trained = new Set(
    records.filter((r) => r.listId !== undefined && workoutListIds.has(r.listId) && r.entryDate.startsWith(key)).map((r) => r.entryDate),
  );
  const wrote = new Set(journalDays.filter((d) => d.count > 0 && d.date.startsWith(key)).map((d) => d.date));
  const length = new Date(month.year, month.month + 1, 0).getDate();

  return Array.from({ length }, (_, index) => {
    const day = `${key}-${pad(index + 1)}`;

    return { day, trained: trained.has(day), wrote: wrote.has(day) };
  });
}

const days = (count: number) => `${count} ${count === 1 ? "day" : "days"}`;

// A calm sentence about the month: counts only, never a target missed
export function activitySentence(month: ActivityDay[]): string {
  const trained = month.filter((d) => d.trained).length;
  const wrote = month.filter((d) => d.wrote).length;

  if (trained === 0 && wrote === 0) return "No training or journaling recorded this month.";
  if (trained === 0) return `No training recorded this month; wrote on ${days(wrote)}.`;
  if (wrote === 0) return `Trained on ${days(trained)}; no journal entries this month.`;

  return `Trained on ${days(trained)} and wrote on ${days(wrote)}.`;
}
