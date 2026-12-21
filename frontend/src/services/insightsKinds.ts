import type { ExpenseRecord, TrackerList } from "../types";
import { habitSummary, meanOf, totalOf } from "./listKinds";
import { addDays, type Month } from "./journalStats";
import { monthName } from "./monthLabel";

export interface KindsList {
  listId: string;
  name: string;
  kind: TrackerList["kind"];
  lines: string[]; // one plain sentence each: the card shows them as they are
}

const pad = (value: number) => String(value).padStart(2, "0");
const days = (count: number) => `${count} ${count === 1 ? "day" : "days"}`;

// What the habit, measure and reading lists add up to in the chosen month. The records are the ones the Insights page
// already read (90 days ending with the month), so a streak can run over the month start but not beyond that window.
export function kindsSummary(lists: TrackerList[], records: ExpenseRecord[], month: Month): KindsList[] {
  const key = `${month.year}-${pad(month.month + 1)}`;
  const last = addDays(`${key}-01`, new Date(month.year, month.month + 1, 0).getDate() - 1);
  const label = monthName(month);
  const nothing = `Nothing logged in ${label}.`;

  return lists
    .filter((entry) => entry.kind !== "spending" && entry.kind !== "workout")
    .map((entry) => {
      const mine = records.filter((record) => record.listId === entry.id && record.entryDate <= last);
      const inMonth = mine.filter((record) => record.entryDate.startsWith(key));
      const base = { listId: entry.id, name: entry.name, kind: entry.kind };

      if (inMonth.length === 0) return { ...base, lines: [nothing] };

      if (entry.kind === "habit") {
        const doneDays = new Map<string, Set<string>>();

        for (const record of inMonth) {
          const habit = record.category.toLowerCase();

          doneDays.set(habit, (doneDays.get(habit) ?? new Set()).add(record.entryDate));
        }

        const best = new Map(habitSummary(mine, last).map((row) => [row.name, row.best]));

        return {
          ...base,
          lines: [...doneDays.entries()]
            .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))
            .map(([habit, set]) => `${habit}: ${days(set.size)} in ${label} · best streak ${days(best.get(habit) ?? 0)}`),
        };
      }

      if (entry.kind === "reading") {
        const newest = [...inMonth].sort((a, b) => (a.entryDate < b.entryDate ? 1 : a.entryDate > b.entryDate ? -1 : a.id < b.id ? -1 : 1));
        const count = inMonth.length;

        return { ...base, lines: [`${count} ${count === 1 ? "book" : "books"} finished in ${label}: ${newest.slice(0, 3).map((r) => r.category).join(", ")}`] };
      }

      // total or average: one line per unit (units ignoring case, never added together)
      const perUnit = new Map<string, { unit: string; byDay: Map<string, string[]> }>();

      for (const record of inMonth) {
        const unit = record.unit.trim();
        const group = perUnit.get(unit.toLowerCase()) ?? { unit, byDay: new Map() };

        group.byDay.set(record.entryDate, [...(group.byDay.get(record.entryDate) ?? []), record.amount]);
        perUnit.set(unit.toLowerCase(), group);
      }

      return {
        ...base,
        lines: [...perUnit.entries()]
          .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))
          .map(([, group]) => {
            const unit = group.unit ? " " + group.unit : "";

            return entry.kind === "total"
              ? `Total in ${label}: ${totalOf([...group.byDay.values()].flat())}${unit}`
              : `Average a day in ${label}: ${meanOf([...group.byDay.values()].map((amounts) => totalOf(amounts)))}${unit}`;
          }),
      };
    });
}
