import { monthBounds, shiftMonth, type Month } from "./journalStats";

// What the chosen month is compared with. A month that is still running is compared with the same days of the month
// before (1 to 24 December with 1 to 24 November): 24 days against 30 would always look like less.
export interface Period {
  from: string; // YYYY-MM-DD
  to: string; // today, or the last day of a finished month
  days: number; // from `from` to `to`, both counted
  beforeFrom: string;
  beforeTo: string;
  whole: boolean; // two whole months
  against: string; // "November" or "the same days in November", after "more than" and "less than"
}

const dateOf = (day: string) => new Date(Number(day.slice(0, 4)), Number(day.slice(5, 7)) - 1, Number(day.slice(8)));

export const shortDay = (day: string): string => dateOf(day).toLocaleDateString(undefined, { day: "numeric", month: "short" });

export const longDay = (day: string): string => dateOf(day).toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" });

export const within = (day: string, from: string, to: string): boolean => from <= day && day <= to;

export function periodOf(month: Month, today: string): Period {
  const { from, to: last } = monthBounds(month);
  const before = monthBounds(shiftMonth(month, -1));
  const whole = last <= today;
  const to = whole ? last : today;
  const sameDay = before.from.slice(0, 8) + to.slice(8);
  const beforeTo = whole || sameDay > before.to ? before.to : sameDay;

  return {
    from, to, days: Number(to.slice(8)), beforeFrom: before.from, beforeTo, whole,
    against: (whole ? "" : "the same days in ") + dateOf(before.from).toLocaleDateString(undefined, { month: "long" }),
  };
}
