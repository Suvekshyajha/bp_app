import type { JournalDay } from "../types";

// A pattern in a few days is a coincidence, so nothing is shown until there are enough of them
export const MIN_MOOD_DAYS = 14; // days with a mood, in all
export const MIN_PER_SIDE = 3; // training days, and other days, each
export const MIN_PER_WEEKDAY = 3; // days with a mood for one weekday

export interface MoodSplit {
  trained: number | null; // average mood on training days, null when there were none
  other: number | null;
  trainedDays: number; // days with a mood that were training days
  otherDays: number;
  enough: boolean; // safe to show the comparison
}

const withMood = (days: JournalDay[]) => days.filter((d) => d.mood);

const average = (sum: number, count: number) => (count > 0 ? sum / count : null);

// The average mood on days the user trained against the other days. A training day with no journal mood counts for
// nothing: the comparison is between days that have a mood.
export function moodSplit(days: JournalDay[], trainingDays: ReadonlySet<string>): MoodSplit {
  let trainedSum = 0, trainedCount = 0, otherSum = 0, otherCount = 0;

  for (const day of withMood(days)) {
    if (trainingDays.has(day.date)) {
      trainedSum += day.mood ?? 0;
      trainedCount += 1;
    } else {
      otherSum += day.mood ?? 0;
      otherCount += 1;
    }
  }

  return {
    trained: average(trainedSum, trainedCount),
    other: average(otherSum, otherCount),
    trainedDays: trainedCount,
    otherDays: otherCount,
    enough: trainedCount + otherCount >= MIN_MOOD_DAYS && trainedCount >= MIN_PER_SIDE && otherCount >= MIN_PER_SIDE,
  };
}

export interface WeekdayMood {
  best: { weekday: number; mood: number } | null; // weekday 0 = Monday
  lowest: { weekday: number; mood: number } | null;
}

const weekdayOf = (date: string) => (new Date(Number(date.slice(0, 4)), Number(date.slice(5, 7)) - 1, Number(date.slice(8))).getDay() + 6) % 7;

// The weekday the user tends to feel best on, and the one they tend to feel lowest on. Needs two weekdays with
// enough days each; says nothing when they are all alike. A tie goes to the earlier weekday.
export function weekdayMood(days: JournalDay[]): WeekdayMood {
  const buckets = Array.from({ length: 7 }, () => ({ sum: 0, count: 0 }));

  for (const day of withMood(days)) {
    const bucket = buckets[weekdayOf(day.date)];

    bucket.sum += day.mood ?? 0;
    bucket.count += 1;
  }

  const eligible = buckets.map((bucket, weekday) => ({ ...bucket, weekday })).filter((bucket) => bucket.count >= MIN_PER_WEEKDAY);

  if (eligible.length < 2) return { best: null, lowest: null };

  // sum / count compared by cross-multiplying, so no rounding decides a tie
  let best = eligible[0], lowest = eligible[0];

  for (const bucket of eligible) {
    if (bucket.sum * best.count > best.sum * bucket.count) best = bucket;
    if (bucket.sum * lowest.count < lowest.sum * bucket.count) lowest = bucket;
  }

  if (best.sum * lowest.count === lowest.sum * best.count) return { best: null, lowest: null };

  return {
    best: { weekday: best.weekday, mood: best.sum / best.count },
    lowest: { weekday: lowest.weekday, mood: lowest.sum / lowest.count },
  };
}
