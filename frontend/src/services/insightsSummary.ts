import { unitName } from "./currencies";
import { formatAmount } from "./expenseText";
import type { Period } from "./insightsPeriod";
import type { SpendingSummary } from "./insightsSpending";
import { moodFor } from "./journalStats";

export interface Counted {
  now: number;
  before: number;
}

export interface MoodAverage {
  mood: number | null;
  days: number; // days with a mood behind it
}

export const MIN_MOOD_DAYS = 3; // days with a mood before an average is shown
const MOOD_STEP = 0.3; // a smaller difference is called the same

export const money = (amount: string, unit: string): string => formatAmount(amount.replace("-", "")) + (unit ? " " + unitName(unit) : "");
export const capital = (text: string): string => text.charAt(0).toUpperCase() + text.slice(1);
export const plural = (count: number, one: string, many: string): string => `${count} ${count === 1 ? one : many}`;

// "900 Rs less than the same days in November"
export function changeText(delta: string, unit: string, against: string): string {
  if (delta === "0") return `no change from ${against}`;

  return `${money(delta, unit)} ${delta.startsWith("-") ? "less" : "more"} than ${against}`;
}

// One sentence starts each section. The comparison stands in the tile at the top, so it is not said again here.
export function spentHeadline(summary: SpendingSummary, unit: string, period: Period, month: string): string {
  if (summary.total === "0") return `Nothing spent in ${month}${period.whole ? "" : " yet"}.`;

  return `You spent ${money(summary.total, unit)} in ${month}.`;
}

export function daysHeadline(what: "trained" | "wrote", days: Counted, period: Period, month: string): string {
  if (days.now === 0) return `${what === "trained" ? "No training" : "Nothing written"} in ${month}${period.whole ? "" : " yet"}.`;

  return `You ${what} on ${plural(days.now, "day", "days")} in ${month}.`;
}

// "2 more than the same days in November"; empty when there is nothing to compare with
export function daysChange(days: Counted, period: Period): string {
  const difference = days.now - days.before;

  if (days.before === 0) return "";

  return difference === 0 ? `no change from ${period.against}` : `${Math.abs(difference)} ${difference > 0 ? "more" : "fewer"} than ${period.against}`;
}

// null while there are too few days with a mood for an average
export function moodSentence(now: MoodAverage, before: MoodAverage, period: Period): string | null {
  if (now.mood === null || now.days < MIN_MOOD_DAYS) return null;

  const difference = before.mood === null || before.days < MIN_MOOD_DAYS ? null : now.mood - before.mood;
  const change = difference === null ? `from ${plural(now.days, "day", "days")}`
    : Math.abs(difference) < MOOD_STEP ? `about the same as ${period.against}`
      : `${difference > 0 ? "better" : "lower"} than ${period.against}`;

  return `Your mood was ${now.mood.toFixed(1)} of 5 (${moodFor(now.mood)?.label ?? ""}), ${change}.`;
}
