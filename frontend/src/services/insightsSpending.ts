import type { ExpenseRecord } from "../types";
import { addAmounts, subtractAmounts } from "./expenseMonths";
import { shiftMonth, type Month } from "./journalStats";

export interface CategoryRow {
  category: string;
  current: string; // spent in the chosen month, in one unit
  previous: string; // spent in the month before
  delta: string; // current - previous, with its sign
}

export interface DayPoint {
  day: string; // YYYY-MM-DD
  total: string; // spent that day
  cumulative: string; // spent from the 1st up to and including that day
}

const pad = (value: number) => String(value).padStart(2, "0");
const keyOf = (month: Month) => `${month.year}-${pad(month.month + 1)}`;
const daysIn = (month: Month) => new Date(month.year, month.month + 1, 0).getDate();

// Dates are compared as text (YYYY-MM): no Date arithmetic, so a time zone can never move a record to another month
const inMonths = (record: ExpenseRecord, keys: string[]) => keys.includes(record.entryDate.slice(0, 7));
const counted = (record: ExpenseRecord, listIds: ReadonlySet<string>) => record.listId !== undefined && listIds.has(record.listId);

// 1 when a is bigger, -1 when smaller, 0 when equal, exact to the cent
function compareAmounts(a: string, b: string): number {
  const difference = subtractAmounts(a, b);

  return difference === "0" ? 0 : difference.startsWith("-") ? -1 : 1;
}

// The units seen in the month and the one before, sorted. Only the given lists count (the spending lists).
export function spendingUnits(records: ExpenseRecord[], listIds: ReadonlySet<string>, month: Month): string[] {
  const keys = [keyOf(month), keyOf(shiftMonth(month, -1))];

  return [...new Set(records.filter((r) => counted(r, listIds) && inMonths(r, keys)).map((r) => r.unit))].sort();
}

// What each category came to this month and last month, in one unit. Biggest this month first, then biggest last
// month, then by name.
export function categoryComparison(records: ExpenseRecord[], listIds: ReadonlySet<string>, month: Month, unit: string): CategoryRow[] {
  const now = keyOf(month);
  const before = keyOf(shiftMonth(month, -1));
  const amounts = new Map<string, { current: string[]; previous: string[] }>();

  for (const record of records) {
    if (!counted(record, listIds) || record.unit !== unit || !inMonths(record, [now, before])) continue;

    const entry = amounts.get(record.category) ?? { current: [], previous: [] };

    (record.entryDate.startsWith(now) ? entry.current : entry.previous).push(record.amount);
    amounts.set(record.category, entry);
  }

  return [...amounts.entries()]
    .map(([category, entry]) => {
      const current = addAmounts(entry.current);
      const previous = addAmounts(entry.previous);

      return { category, current, previous, delta: subtractAmounts(current, previous) };
    })
    .sort((a, b) => compareAmounts(b.current, a.current) || compareAmounts(b.previous, a.previous) || a.category.localeCompare(b.category));
}

// One point per day of the month: what was spent that day and the running total, in one unit
export function dailySpending(records: ExpenseRecord[], listIds: ReadonlySet<string>, month: Month, unit: string): DayPoint[] {
  const key = keyOf(month);
  const byDay = new Map<string, string[]>();

  for (const record of records) {
    if (!counted(record, listIds) || record.unit !== unit || !record.entryDate.startsWith(key)) continue;

    byDay.set(record.entryDate, [...(byDay.get(record.entryDate) ?? []), record.amount]);
  }

  let cumulative = "0";

  return Array.from({ length: daysIn(month) }, (_, index) => {
    const day = `${key}-${pad(index + 1)}`;
    const total = addAmounts(byDay.get(day) ?? []);

    cumulative = addAmounts([cumulative, total]);

    return { day, total, cumulative };
  });
}
