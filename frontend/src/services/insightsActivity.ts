import type { ExpenseRecord, JournalDay } from "../types";
import { within, type Period } from "./insightsPeriod";
import type { Month } from "./journalStats";

export interface ActivityDay {
  day: string; // YYYY-MM-DD
  spent: boolean; // money was spent, in any currency
  trained: boolean; // a record in a workout list
  wrote: boolean; // at least one journal entry
}

const pad = (value: number) => String(value).padStart(2, "0");

// One entry per day of the month: whether the user spent money, trained and wrote. `money` is spendingOf().counted. Dates are compared as text.
export function activityDays(
  records: ExpenseRecord[],
  workoutListIds: ReadonlySet<string>,
  journalDays: JournalDay[],
  month: Month,
  money: ExpenseRecord[] = [],
): ActivityDay[] {
  const key = `${month.year}-${pad(month.month + 1)}`;
  const trained = new Set(
    records.filter((r) => r.listId !== undefined && workoutListIds.has(r.listId) && r.entryDate.startsWith(key)).map((r) => r.entryDate),
  );
  const wrote = new Set(journalDays.filter((d) => d.count > 0 && d.date.startsWith(key)).map((d) => d.date));
  const spent = new Set(money.filter((r) => Number(r.amount) > 0 && r.entryDate.startsWith(key)).map((r) => r.entryDate));
  const length = new Date(month.year, month.month + 1, 0).getDate();

  return Array.from({ length }, (_, index) => {
    const day = `${key}-${pad(index + 1)}`;

    return { day, spent: spent.has(day), trained: trained.has(day), wrote: wrote.has(day) };
  });
}

export interface TrainingRow {
  exercise: string;
  days: number; // two entries on one day are one day
  entries: ExpenseRecord[]; // the newest first
}

// What was trained in the period, one row per exercise whatever its capitals, the one done on most days first
export function trainingRows(records: ExpenseRecord[], workoutListIds: ReadonlySet<string>, period: Period): TrainingRow[] {
  const found = new Map<string, ExpenseRecord[]>();

  for (const record of records) {
    if (record.listId === undefined || !workoutListIds.has(record.listId) || !within(record.entryDate, period.from, period.to)) continue;

    const key = record.category.trim().toLowerCase();

    found.set(key, [...(found.get(key) ?? []), record]);
  }

  return [...found.values()]
    .map((entries) => ({
      exercise: entries[0].category.trim(),
      days: new Set(entries.map((entry) => entry.entryDate)).size,
      entries: entries.sort((a, b) => (a.entryDate < b.entryDate ? 1 : a.entryDate > b.entryDate ? -1 : a.id < b.id ? -1 : 1)),
    }))
    .sort((a, b) => b.days - a.days || a.exercise.localeCompare(b.exercise));
}
