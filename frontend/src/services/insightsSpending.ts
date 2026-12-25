import type { ExpenseRecord, TrackerList } from "../types";
import { isCurrency } from "./currencies";
import { addAmounts, subtractAmounts } from "./expenseMonths";
import { within, type Period } from "./insightsPeriod";
import { addDays } from "./journalStats";

export interface Spending {
  counted: ExpenseRecord[]; // money that was spent, one spelling per unit
  waiting: ExpenseRecord[]; // priced checklist items that are not ticked: not spent yet
  things: ExpenseRecord[]; // quantities in a spending list ("62 packets" of milk): never money
  unnamed: ExpenseRecord[]; // no unit, while the others name several currencies: nobody can tell which one it is
  assumed: ReadonlySet<string>; // counted records saved without a unit, taken as the only currency the user has
}

export interface CategoryRow {
  category: string;
  current: string;
  previous: string;
  delta: string; // current - previous, with its sign
  share: number; // percent of the period's spending, 0 to 100, not rounded
}

export interface SpendingSummary {
  total: string;
  before: string;
  delta: string;
  perDay: number; // over every day of the period, days without spending too
  rows: CategoryRow[];
}

export interface DayPoint {
  day: string; // YYYY-MM-DD
  total: string; // spent that day
  cumulative: string; // spent from the first day up to and including this one
}

// "Rs", "rs" and "Rs." are one currency. Different ones ("Rs", "USD") are never joined.
const unitKey = (unit: string) => unit.trim().replace(/\.$/, "").toLowerCase();

const categoryKey = (category: string) => category.trim().toLowerCase();

// Every spelling of a name ("Food", "food") mapped to the one used most
function usualSpelling(names: string[], keyOf: (name: string) => string): (name: string) => string {
  const spellings = new Map<string, Map<string, number>>();

  for (const name of names) {
    const seen = spellings.get(keyOf(name)) ?? new Map<string, number>();

    spellings.set(keyOf(name), seen.set(name.trim(), (seen.get(name.trim()) ?? 0) + 1));
  }

  const usual = new Map([...spellings].map(([key, seen]) => [key, [...seen].sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1))[0][0]]));

  return (name) => usual.get(keyOf(name)) ?? name;
}

// The money in every list but the workouts, with one spelling for each unit and category. In a spending list everything
// belongs here, in another kind of list only what has a currency. A checklist item counts once it is ticked, as it does
// in the budgets. A bare number is money in the one currency the user has, or in none when they never name one.
export function spendingOf(records: ExpenseRecord[], lists: TrackerList[]): Spending {
  const spending = new Map(lists.filter((entry) => entry.kind !== "workout").map((entry) => [entry.id, entry]));
  const mine = records.filter((record) => {
    const list = spending.get(record.listId ?? "");

    return list !== undefined && (list.kind === "spending" || isCurrency(record.unit));
  });
  const unitOf = usualSpelling(mine.map((record) => record.unit), unitKey);
  const categoryOf = usualSpelling(mine.map((record) => record.category), categoryKey);
  const tidy = mine.map((record) => ({ ...record, unit: unitOf(record.unit), category: categoryOf(record.category) }));
  const isWaiting = (record: ExpenseRecord) => Boolean(spending.get(record.listId ?? "")?.checklist) && !record.done;

  const currencies = [...new Set(tidy.map((record) => record.unit).filter(isCurrency))];
  const only = currencies.length === 1 ? currencies[0] : null;
  const isBare = (record: ExpenseRecord) => !record.unit.trim();
  const isMoney = (record: ExpenseRecord) => (isBare(record) ? currencies.length === 0 || only !== null : isCurrency(record.unit));
  const inCurrency = (record: ExpenseRecord) => (only !== null && isBare(record) ? { ...record, unit: only } : record);
  const spent = tidy.filter((record) => !isWaiting(record));

  return {
    counted: spent.filter(isMoney).map(inCurrency),
    waiting: tidy.filter((record) => isWaiting(record) && isMoney(record) && Number(record.amount) > 0).map(inCurrency),
    things: spent.filter((record) => record.unit.trim() && !isMoney(record)),
    unnamed: spent.filter((record) => isBare(record) && !isMoney(record) && Number(record.amount) > 0),
    assumed: new Set(only === null ? [] : spent.filter((record) => isBare(record) && Number(record.amount) > 0).map((record) => record.id)),
  };
}

// The units used in the period or the one before it, the most used first
export function spendingUnits(records: ExpenseRecord[], period: Period): string[] {
  const uses = new Map<string, number>();

  for (const { entryDate, unit } of records) {
    if (within(entryDate, period.beforeFrom, period.to)) uses.set(unit, (uses.get(unit) ?? 0) + 1);
  }

  return [...uses].sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1)).map(([unit]) => unit);
}

const sumOf = (records: ExpenseRecord[]) => addAmounts(records.map((record) => record.amount));

export function spentBetween(records: ExpenseRecord[], unit: string, from: string, to: string): string {
  return sumOf(records.filter((record) => record.unit === unit && within(record.entryDate, from, to)));
}

// What was spent in the period and in the one it is compared with, in one unit. Biggest group first; a group is a
// category unless `groupOf` says otherwise.
export function spendingSummary(
  records: ExpenseRecord[], period: Period, unit: string, groupOf: (record: ExpenseRecord) => string = (record) => record.category,
): SpendingSummary {
  const mine = records.filter((record) => record.unit === unit);
  const now = mine.filter((record) => within(record.entryDate, period.from, period.to));
  const before = mine.filter((record) => within(record.entryDate, period.beforeFrom, period.beforeTo));
  const total = sumOf(now);
  const beforeTotal = sumOf(before);

  const rows = [...new Set([...now, ...before].map(groupOf))].map((category) => {
    const current = sumOf(now.filter((record) => groupOf(record) === category));
    const previous = sumOf(before.filter((record) => groupOf(record) === category));

    return {
      category, current, previous, delta: subtractAmounts(current, previous),
      share: Number(total) > 0 ? (100 * Number(current)) / Number(total) : 0,
    };
  });

  return {
    total, before: beforeTotal, delta: subtractAmounts(total, beforeTotal), perDay: Number(total) / period.days,
    rows: rows.sort((a, b) => Number(b.current) - Number(a.current) || Number(b.previous) - Number(a.previous) || a.category.localeCompare(b.category)),
  };
}

// One point per day with that day's spending and the running total, in one unit
export function runningTotal(records: ExpenseRecord[], unit: string, from: string, to: string): DayPoint[] {
  const byDay = new Map<string, string[]>();

  for (const record of records) {
    if (record.unit === unit) byDay.set(record.entryDate, [...(byDay.get(record.entryDate) ?? []), record.amount]);
  }

  const points: DayPoint[] = [];
  let cumulative = "0";

  for (let day = from; day <= to; day = addDays(day, 1)) {
    const total = addAmounts(byDay.get(day) ?? []);

    cumulative = addAmounts([cumulative, total]);
    points.push({ day, total, cumulative });
  }

  return points;
}

// The entries of the period in one unit, the newest first
export function entriesOf(records: ExpenseRecord[], unit: string, period: Period): ExpenseRecord[] {
  return records
    .filter((record) => record.unit === unit && Number(record.amount) > 0 && within(record.entryDate, period.from, period.to))
    .sort((a, b) => (a.entryDate < b.entryDate ? 1 : a.entryDate > b.entryDate ? -1 : a.id < b.id ? -1 : 1));
}

export interface NoPrice {
  id: string;
  title: string;
  amount: string; // as it was saved: "62" of "packets", or "30" of nothing
  unit: string; // "" = no currency was given
  days: string[]; // the days it was saved on, the newest first
}

// What was bought in the period but cannot be counted as money: quantities ("62 packets"), added up for each thing and
// unit, and bare numbers, each by itself because nobody can tell that two of them are the same currency
export function withoutPrice(spending: Spending, period: Period): NoPrice[] {
  const found = new Map<string, NoPrice>();
  const newest = [...spending.things, ...spending.unnamed]
    .filter((record) => Number(record.amount) > 0 && within(record.entryDate, period.from, period.to))
    .sort((a, b) => (a.entryDate < b.entryDate ? 1 : a.entryDate > b.entryDate ? -1 : a.id < b.id ? -1 : 1));

  for (const { id, category, amount, unit, entryDate } of newest) {
    const key = unit.trim() ? JSON.stringify([category, unit]) : id;
    const before = found.get(key);

    found.set(key, before
      ? { ...before, amount: addAmounts([before.amount, amount]), days: before.days.includes(entryDate) ? before.days : [...before.days, entryDate] }
      : { id, title: category, amount, unit: unit.trim(), days: [entryDate] });
  }

  return [...found.values()];
}

// The entries of the period in every currency, the newest first
export function purchasesOf(spending: Spending, period: Period): ExpenseRecord[] {
  return [...new Set(spending.counted.map((record) => record.unit))]
    .flatMap((unit) => entriesOf(spending.counted, unit, period))
    .sort((a, b) => (a.entryDate < b.entryDate ? 1 : a.entryDate > b.entryDate ? -1 : a.id < b.id ? -1 : 1));
}

export interface IdleList {
  id: string;
  name: string;
  why: string;
}

// The spending lists with nothing in the total of the period, and the reason, so no list seems to be forgotten
export function idleLists(records: ExpenseRecord[], lists: TrackerList[], spending: Spending, period: Period): IdleList[] {
  const inPeriod = (record: ExpenseRecord) => within(record.entryDate, period.from, period.to);
  const counts = new Set(spending.counted.filter((record) => inPeriod(record) && Number(record.amount) > 0).map((record) => record.listId));

  return lists.filter((list) => list.kind === "spending" && !counts.has(list.id)).map((list) => {
    const mine = records.filter((record) => record.listId === list.id && inPeriod(record));
    const open = list.checklist ? mine.filter((record) => !record.done).length : 0;
    const why = mine.length === 0 ? "nothing saved in this month" : open > 0 ? `${open} not ticked yet` : "no prices saved";

    return { id: list.id, name: list.name, why };
  });
}

// A round number at or above the highest value, for the top of the chart
export function roundTop(value: number): number {
  if (value <= 0) return 1;

  const size = 10 ** Math.floor(Math.log10(value));

  return (([1, 1.5, 2, 3, 4, 5, 6, 8].find((step) => step * size >= value) ?? 10) * size);
}
