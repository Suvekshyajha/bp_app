import type { ExpenseRecord } from "../types";
import { addAmounts } from "./expenseMonths";
import { addDays } from "./journalStats";
import { formatAmount } from "./expenseText";

// Everything the workout page shows is worked out here, from the saved
// records: days, streaks, month totals and personal bests. Days are
// YYYY-MM-DD strings in the user's own calendar.

const parts = (day: string) => day.split("-").map(Number) as [number, number, number];

// The Monday of the week a day is in
export function weekStart(day: string): string {
  const [year, month, date] = parts(day);
  const lead = (new Date(year, month - 1, date).getDay() + 6) % 7;

  return addDays(day, -lead);
}

export const trainingDays = (records: Pick<ExpenseRecord, "entryDate">[]): Set<string> =>
  new Set(records.map((record) => record.entryDate));

// Weeks in a row with at least `goal` workout days. The week in progress counts
// once it has reached the goal, and never breaks the run while it has not.
export function weekStreak(days: ReadonlySet<string>, goal: number, today: string): { current: number; longest: number } {
  const counts = new Map<string, number>();

  for (const day of days) counts.set(weekStart(day), (counts.get(weekStart(day)) ?? 0) + 1);

  const met = (week: string) => (counts.get(week) ?? 0) >= goal;
  const thisWeek = weekStart(today);
  let cursor = met(thisWeek) ? thisWeek : addDays(thisWeek, -7);
  let current = 0;

  while (met(cursor)) {
    current += 1;
    cursor = addDays(cursor, -7);
  }

  let longest = 0;
  let run = 0;
  let previous = "";

  for (const week of [...counts.keys()].filter(met).sort()) {
    run = previous && addDays(previous, 7) === week ? run + 1 : 1;
    longest = Math.max(longest, run);
    previous = week;
  }

  return { current, longest };
}

// A calm sentence about the day streak: never a scolding, never a loss
export function workoutRhythm(current: number, trainedToday: boolean): string {
  if (current >= 2) return `${current} days in a row. Rest days are part of training.`;
  if (current === 1) return trainedToday ? "You trained today." : "You trained yesterday. Today is open whenever you like.";
  return "Log a workout whenever you like. There is no schedule.";
}

export interface MonthSummary {
  days: number;
  workouts: number;
  minutes: number;
  sets: number;
  distance: { unit: string; total: string }[];
}

// One month ("2026-12"): days trained, workouts logged, minutes, sets and distance per unit
export function monthSummary(records: ExpenseRecord[], month: string): MonthSummary {
  const inMonth = records.filter((record) => record.entryDate.startsWith(month));
  const distances = new Map<string, string[]>();

  for (const record of inMonth) {
    if (Number(record.amount) > 0) distances.set(record.unit, [...(distances.get(record.unit) ?? []), record.amount]);
  }

  return {
    days: trainingDays(inMonth).size,
    workouts: inMonth.length,
    minutes: inMonth.reduce((sum, record) => sum + (record.minutes ?? 0), 0),
    sets: inMonth.reduce((sum, record) => sum + (record.sets ?? 0), 0),
    distance: [...distances.keys()].sort().map((unit) => ({ unit, total: addAmounts(distances.get(unit)!) })),
  };
}

export interface Best {
  exercise: string;
  kind: "weight" | "time" | "distance";
  text: string;
  day: string;
}

const KIND_ORDER = { weight: 0, time: 1, distance: 2 } as const;

// The best of each exercise: the heaviest weight (per weight unit), the longest
// time and the longest distance (per distance unit). A tie goes to the latest day.
export function personalBests(records: ExpenseRecord[]): Best[] {
  const best = new Map<string, { key: string; value: number; record: ExpenseRecord; best: Best }>();

  const offer = (key: string, value: number, record: ExpenseRecord, found: Best) => {
    const held = best.get(key);

    if (!held || value > held.value || (value === held.value && record.entryDate > held.record.entryDate)) {
      best.set(key, { key, value, record, best: found });
    }
  };

  for (const record of records) {
    const exercise = record.category;

    if (record.weight && Number(record.weight) > 0) {
      const unit = record.weightUnit ?? "";
      const shape = record.sets && record.reps ? ` (${record.sets} x ${record.reps})` : "";

      offer(`weight|${exercise}|${unit}`, Number(record.weight), record, {
        exercise, kind: "weight", text: formatAmount(record.weight) + (unit ? " " + unit : "") + shape, day: record.entryDate,
      });
    }

    if (record.minutes) {
      offer(`time|${exercise}`, record.minutes, record, { exercise, kind: "time", text: `${record.minutes} min`, day: record.entryDate });
    }

    if (Number(record.amount) > 0) {
      offer(`distance|${exercise}|${record.unit}`, Number(record.amount), record, {
        exercise, kind: "distance", text: formatAmount(record.amount) + (record.unit ? " " + record.unit : ""), day: record.entryDate,
      });
    }
  }

  // By exercise, then weight / time / distance, then unit (the key ends with it)
  return [...best.values()]
    .sort((a, b) =>
      a.best.exercise.localeCompare(b.best.exercise) || KIND_ORDER[a.best.kind] - KIND_ORDER[b.best.kind] || a.key.localeCompare(b.key))
    .map((entry) => entry.best);
}

// "3 x 10 at 40 kg, 25 min": the distance first, then the details
export function describeWorkout(record: ExpenseRecord): string {
  const lead = record.sets && record.reps ? `${record.sets} x ${record.reps}` : record.sets ? `${record.sets} sets` : record.reps ? `${record.reps} reps` : "";
  const load = record.weight ? "at " + formatAmount(record.weight) + (record.weightUnit ? " " + record.weightUnit : "") : "";
  const distance = Number(record.amount) > 0 ? formatAmount(record.amount) + (record.unit ? " " + record.unit : "") : "";
  const strength = [lead, load].filter(Boolean).join(" ");

  return [distance, strength, record.minutes ? `${record.minutes} min` : ""].filter(Boolean).join(", ");
}
