import type { ExpenseRecord } from "../types";
import { addDays } from "./journalStats";

// What a habit, a measure (water, sleep) or a reading list shows. Everything is worked out here from the saved
// records: no model, and dates are compared as text (YYYY-MM-DD), never by subtracting times.

// ---------- habits ----------

export interface HabitRow {
  name: string;
  current: number; // days in a row, still alive when today is not done yet but yesterday was
  best: number;
  doneThisMonth: number;
  doneToday: boolean;
}

export function habitSummary(records: ExpenseRecord[], today: string): HabitRow[] {
  const byHabit = new Map<string, Set<string>>();

  for (const record of records) {
    const name = record.category.toLowerCase();

    if (!byHabit.has(name)) byHabit.set(name, new Set());

    byHabit.get(name)?.add(record.entryDate);
  }

  const month = today.slice(0, 7);

  return [...byHabit.entries()]
    .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))
    .map(([name, set]) => {
      const days = [...set].filter((day) => day <= today).sort(); // a day ahead cannot be part of today's streak
      const done = new Set(days);
      let best = 0, run = 0, previous = "";

      for (const day of days) {
        run = previous && addDays(previous, 1) === day ? run + 1 : 1;
        best = Math.max(best, run);
        previous = day;
      }

      let current = 0;
      let cursor = done.has(today) ? today : addDays(today, -1);

      while (done.has(cursor)) {
        current += 1;
        cursor = addDays(cursor, -1);
      }

      return { name, current, best, doneThisMonth: days.filter((day) => day.startsWith(month)).length, doneToday: done.has(today) };
    });
}

// ---------- measures ----------

const SCALE = 4; // the records service keeps up to 4 decimals

const toScaled = (amount: string): bigint => {
  const [whole, decimals = ""] = amount.split(".");

  return BigInt(whole) * 10n ** BigInt(SCALE) + BigInt((decimals + "0".repeat(SCALE)).slice(0, SCALE));
};

const fromScaled = (value: bigint, places: number): string => {
  const drop = 10n ** BigInt(SCALE - places);
  const rounded = (value + drop / 2n) / drop; // half up, on whole numbers
  const unit = 10n ** BigInt(places);
  const rest = (rounded % unit).toString().padStart(places, "0").replace(/0+$/, "");

  return rest ? `${rounded / unit}.${rest}` : String(rounded / unit);
};

// Exact sum and mean of amounts written as text (up to 4 decimals), as text: the sum keeps its decimals, the mean has at
// most 2 (rounded half up).
export const totalOf = (values: string[]): string => fromScaled(values.reduce((sum, value) => sum + toScaled(value), 0n), SCALE);

export const meanOf = (values: string[]): string =>
  values.length === 0 ? "0" : fromScaled(values.reduce((sum, value) => sum + toScaled(value), 0n) / BigInt(values.length), 2);

export interface MeasureRow {
  unit: string;
  perDay: { day: string; value: string }[]; // the last 14 days that have a record, oldest first
  thisWeek: string | null; // null = nothing recorded
  lastWeek: string | null;
}

const monday = (day: string) => {
  const [year, month, date] = day.split("-").map(Number);
  const back = (new Date(year, month - 1, date).getDay() + 6) % 7; // Monday = 0

  return addDays(day, -back);
};

// "total": the week's sum. "average": the mean of the days that have a record (a day is the sum of its records).
// One row per unit, units compared ignoring case and never added together.
export function measureSummary(records: ExpenseRecord[], mode: "total" | "average", today: string): MeasureRow[] {
  const groups = new Map<string, { label: string; labelDay: string; days: Map<string, bigint> }>();

  for (const record of records) {
    const key = record.unit.trim().toLowerCase();
    const group = groups.get(key) ?? { label: record.unit.trim(), labelDay: "", days: new Map() };

    if (record.entryDate > group.labelDay) {
      group.label = record.unit.trim();
      group.labelDay = record.entryDate;
    }

    group.days.set(record.entryDate, (group.days.get(record.entryDate) ?? 0n) + toScaled(record.amount));
    groups.set(key, group);
  }

  const thisMonday = monday(today);
  const lastMonday = addDays(thisMonday, -7);
  const window = addDays(today, -13);

  const figure = (days: Map<string, bigint>, from: string, to: string): string | null => {
    const inside = [...days.entries()].filter(([day]) => day >= from && day <= to);

    if (inside.length === 0) return null;

    const sum = inside.reduce((total, [, value]) => total + value, 0n);

    return fromScaled(mode === "total" ? sum : sum / BigInt(inside.length), mode === "total" ? SCALE : 2);
  };

  return [...groups.entries()]
    .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))
    .map(([, group]) => ({
      unit: group.label,
      perDay: [...group.days.entries()]
        .filter(([day]) => day >= window && day <= today)
        .sort(([a], [b]) => (a < b ? -1 : 1))
        .map(([day, value]) => ({ day, value: fromScaled(value, SCALE) })),
      thisWeek: figure(group.days, thisMonday, today),
      lastWeek: figure(group.days, lastMonday, addDays(thisMonday, -1)),
    }));
}

// ---------- reading ----------

export interface ReadingSummary {
  thisYear: number;
  thisMonth: number;
  titles: { id: string; title: string; day: string }[]; // newest first
}

export function readingSummary(records: ExpenseRecord[], today: string): ReadingSummary {
  const titles = records
    .map((record) => ({ id: record.id, title: record.category, day: record.entryDate }))
    .sort((a, b) => (a.day !== b.day ? (a.day < b.day ? 1 : -1) : a.title < b.title ? -1 : a.title > b.title ? 1 : a.id < b.id ? -1 : 1));

  return {
    thisYear: titles.filter((t) => t.day.startsWith(today.slice(0, 4))).length,
    thisMonth: titles.filter((t) => t.day.startsWith(today.slice(0, 7))).length,
    titles,
  };
}
