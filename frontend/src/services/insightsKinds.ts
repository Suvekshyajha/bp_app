import type { ExpenseRecord, TrackerList } from "../types";
import { within, type Period } from "./insightsPeriod";
import { habitSummary, meanOf, totalOf } from "./listKinds";

export interface KindTile {
  title: string;
  value: string;
  note: string;
}

export interface KindsList {
  listId: string;
  name: string;
  kind: TrackerList["kind"]; // "spending": quantities saved in spending lists
  tiles: KindTile[]; // empty: nothing logged in the period
}

const days = (count: number) => `${count} ${count === 1 ? "day" : "days"}`;
const byName = ([a]: [string, unknown], [b]: [string, unknown]) => (a < b ? -1 : a > b ? 1 : 0);

// What the habit, measure and reading lists come to in the period. The records are the ones the page already read
// (90 days), so a streak can run over the start of the month but not beyond that window.
export function kindsSummary(lists: TrackerList[], records: ExpenseRecord[], period: Period): KindsList[] {
  return lists
    .filter((entry) => entry.kind !== "spending" && entry.kind !== "workout")
    .map((entry) => {
      const mine = records.filter((record) => record.listId === entry.id && record.entryDate <= period.to);
      const inPeriod = mine.filter((record) => within(record.entryDate, period.from, period.to));

      return { listId: entry.id, name: entry.name, kind: entry.kind, tiles: inPeriod.length ? tilesOf(entry.kind, mine, inPeriod, period) : [] };
    });
}

// Quantities saved in spending lists, one tile per thing and unit, the ones logged on most days first
export function thingTiles(things: ExpenseRecord[], period: Period): KindTile[] {
  const found = new Map<string, { title: string; unit: string; amounts: string[]; on: Set<string> }>();

  for (const { category, unit, amount, entryDate } of things) {
    if (!within(entryDate, period.from, period.to) || Number(amount) <= 0) continue;

    const key = JSON.stringify([category, unit]);
    const thing = found.get(key) ?? { title: category, unit, amounts: [], on: new Set<string>() };

    thing.amounts.push(amount);
    thing.on.add(entryDate);
    found.set(key, thing);
  }

  return [...found.values()]
    .sort((a, b) => b.on.size - a.on.size || a.title.localeCompare(b.title) || a.unit.localeCompare(b.unit))
    .map(({ title, unit, amounts, on }) => ({ title, value: `${totalOf(amounts)} ${unit}`, note: `on ${days(on.size)}` }));
}

function tilesOf(kind: TrackerList["kind"], mine: ExpenseRecord[], inPeriod: ExpenseRecord[], period: Period): KindTile[] {
  if (kind === "habit") {
    const done = new Map<string, Set<string>>();

    for (const record of inPeriod) {
      const habit = record.category.toLowerCase();

      done.set(habit, (done.get(habit) ?? new Set()).add(record.entryDate));
    }

    const best = new Map(habitSummary(mine, period.to).map((row) => [row.name, row.best]));

    return [...done].sort(byName).map(([habit, set]) => ({
      title: habit, value: `${set.size} of ${days(period.days)}`, note: `longest run ${days(best.get(habit) ?? 0)}`,
    }));
  }

  if (kind === "reading") {
    const newest = [...inPeriod].sort((a, b) => (a.entryDate < b.entryDate ? 1 : a.entryDate > b.entryDate ? -1 : a.id < b.id ? -1 : 1));

    return [{
      title: "finished", value: `${newest.length} ${newest.length === 1 ? "book" : "books"}`,
      note: newest.slice(0, 3).map((record) => record.category).join(", ") + (newest.length > 3 ? ` and ${newest.length - 3} more` : ""),
    }];
  }

  // total or average: one tile per unit (whatever its capitals), never added together
  const perUnit = new Map<string, { unit: string; byDay: Map<string, string[]> }>();

  for (const record of inPeriod) {
    const unit = record.unit.trim();
    const group = perUnit.get(unit.toLowerCase()) ?? { unit, byDay: new Map<string, string[]>() };

    group.byDay.set(record.entryDate, [...(group.byDay.get(record.entryDate) ?? []), record.amount]);
    perUnit.set(unit.toLowerCase(), group);
  }

  return [...perUnit].sort(byName).map(([, { unit, byDay }]) => {
    const named = (value: string) => value + (unit ? " " + unit : "");
    const mean = named(meanOf([...byDay.values()].map((amounts) => totalOf(amounts))));

    return kind === "total"
      ? { title: "in total", value: named(totalOf([...byDay.values()].flat())), note: byDay.size === 1 ? "logged on 1 day" : `about ${mean} on each of ${days(byDay.size)} logged` }
      : { title: "on average", value: mean, note: `a day, over ${days(byDay.size)} logged` };
  });
}
