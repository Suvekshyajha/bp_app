import type { BudgetCardData } from "../types";
import { subtractAmounts, addAmounts } from "./expenseMonths";
import { formatAmount } from "./expenseText";
import type { Period } from "./insightsPeriod";
import type { SpendingSummary } from "./insightsSpending";
import { moodFor } from "./journalStats";

export interface Tile {
  id: "spent" | "budget" | "trained" | "wrote" | "mood";
  label: string;
  value: string;
  note: string;
}

export interface Counted {
  now: number;
  before: number;
}

export interface MoodAverage {
  mood: number | null;
  days: number; // days with a mood behind it
}

const MIN_MOOD_DAYS = 3; // days with a mood before an average is shown
const MOOD_STEP = 0.3; // a smaller difference is called the same
const NOTABLE = 5; // percent of the spending before: a smaller change does not stand out
const MOST_HIGHLIGHTS = 4;

export const money = (amount: string, unit: string): string => formatAmount(amount.replace("-", "")) + (unit ? " " + unit : "");
export const capital = (text: string): string => text.charAt(0).toUpperCase() + text.slice(1);
const plural = (count: number, one: string, many: string) => `${count} ${count === 1 ? one : many}`;

// "900 Rs less than by 24 Nov"
export function changeText(delta: string, unit: string, against: string): string {
  if (delta === "0") return `the same as ${against}`;

  return `${money(delta, unit)} ${delta.startsWith("-") ? "less" : "more"} than ${against}`;
}

export function spentTile(summary: SpendingSummary, unit: string, period: Period): Tile {
  return {
    id: "spent", label: "Spent", value: money(summary.total, unit),
    note: summary.before === "0" ? `nothing saved ${period.against} to compare` : changeText(summary.delta, unit, period.against),
  };
}

// What is left of the budgets now. Budgets in different currencies are counted, not added.
export function budgetTile(budgets: BudgetCardData[]): Tile | null {
  if (budgets.length === 0) return null;

  const over = budgets.filter((card) => card.over).length;
  const base = { id: "budget" as const, label: "Budget left" };

  if (budgets.length > 1 && (over > 0 || new Set(budgets.map((card) => card.unit.toLowerCase())).size > 1)) {
    return { ...base, label: "Budgets", value: over > 0 ? `${over} over` : "All fine", note: `${budgets.length - over} of ${budgets.length} within budget` };
  }

  const budget = addAmounts(budgets.map((card) => card.budget));
  const spent = addAmounts(budgets.map((card) => card.spent));
  const left = subtractAmounts(budget, spent);
  const used = Number(budget) > 0 ? Math.round((100 * Number(spent)) / Number(budget)) : 100;

  return {
    ...base, label: left.startsWith("-") ? "Over budget" : "Budget left", value: money(left, budgets[0].unit),
    note: `${used}% used` + (budgets.length > 1 ? ` in ${budgets.length} budgets` : ` in ${budgets[0].list_name}`),
  };
}

export function daysTile(id: "trained" | "wrote", days: Counted, period: Period): Tile {
  const difference = days.now - days.before;

  return {
    id, label: id === "trained" ? "Trained" : "Wrote", value: plural(days.now, "day", "days"),
    note: difference === 0 ? `the same as ${period.against}` : `${Math.abs(difference)} ${difference > 0 ? "more" : "fewer"} than ${period.against}`,
  };
}

export function moodTile(now: MoodAverage, before: MoodAverage, period: Period): Tile | null {
  if (now.days === 0) return null;

  const base = { id: "mood" as const, label: "Mood" };

  if (now.mood === null || now.days < MIN_MOOD_DAYS) {
    return { ...base, value: "Too early", note: `${plural(now.days, "day", "days")} with a mood, needs ${MIN_MOOD_DAYS}` };
  }

  const difference = before.mood === null || before.days < MIN_MOOD_DAYS ? null : now.mood - before.mood;
  const change = difference === null ? `from ${plural(now.days, "day", "days")}`
    : Math.abs(difference) < MOOD_STEP ? `about the same as ${period.against}`
      : `${difference > 0 ? "better" : "lower"} than ${period.against}`;

  return { ...base, value: `${now.mood.toFixed(1)} of 5`, note: `${moodFor(now.mood)?.label ?? ""}, ${change}` };
}

// The few things worth knowing first, in fixed sentences. Nothing notable: an empty list.
export function highlights({ summary, unit, period, budgets, trained }: {
  summary: SpendingSummary | null;
  unit: string;
  period: Period;
  budgets: BudgetCardData[];
  trained: Counted | null;
}): string[] {
  const found: string[] = [];

  for (const card of budgets) {
    const used = Number(card.budget) > 0 ? (100 * Number(card.spent)) / Number(card.budget) : 0;

    if (card.over) found.push(`${card.list_name} is over budget by ${money(card.remaining, card.unit)}.`);
    else if (used >= 80) found.push(`${card.list_name} has ${money(card.remaining, card.unit)} left: ${Math.floor(used)}% of the budget is used.`);
  }

  if (summary && summary.before !== "0") {
    const notable = summary.rows.filter((row) => 100 * Math.abs(Number(row.delta)) >= NOTABLE * Number(summary.before));
    const up = notable.filter((row) => Number(row.delta) > 0).sort((a, b) => Number(b.delta) - Number(a.delta))[0];
    const down = notable.filter((row) => Number(row.delta) < 0).sort((a, b) => Number(a.delta) - Number(b.delta))[0];

    if (up) found.push(`${capital(up.category)} went up the most: ${changeText(up.delta, unit, period.against)}.`);
    if (down) found.push(`${capital(down.category)} went down the most: ${changeText(down.delta, unit, period.against)}.`);
  }

  const first = summary?.rows[0];

  if (first && first.share >= 40 && (summary?.rows.length ?? 0) > 1) found.push(`${capital(first.category)} is ${Math.round(first.share)}% of what you spent.`);

  if (trained && Math.abs(trained.now - trained.before) >= 2) {
    const more = trained.now - trained.before;

    found.push(`You trained on ${plural(trained.now, "day", "days")}, ${Math.abs(more)} ${more > 0 ? "more" : "fewer"} than ${period.against}.`);
  }

  return found.slice(0, MOST_HIGHLIGHTS);
}
