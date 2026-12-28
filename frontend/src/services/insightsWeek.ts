import type { ExpenseRecord, JournalDay } from "../types";
import { unitName } from "./currencies";
import { moodBetween } from "./insightsMood";
import { within, type Period } from "./insightsPeriod";
import { spendingSummary, spendingUnits } from "./insightsSpending";
import { MIN_MOOD_DAYS, capital, changeText, daysChange, money, plural } from "./insightsSummary";
import { addDays, moodFor } from "./journalStats";
import { weekStart } from "./workoutStats";

const MAX_UNITS = 3;
const MOOD_STEP = 0.3; // a smaller difference is called the same, as in the month

export interface WeekLine {
  id: string;
  label: string;
  value: string;
  notes: string[];
}

// The last week that is over, Monday to Sunday, and the one before it
export function lastWeek(today: string): Period {
  const monday = weekStart(today);

  return {
    from: addDays(monday, -7), to: addDays(monday, -1), days: 7, beforeFrom: addDays(monday, -14), beforeTo: addDays(monday, -8),
    whole: true, against: "the week before",
  };
}

// The week in a few lines. A source that is null was not loaded and has no line; one with nothing in either week has
// none either, so an empty list means that there is nothing to review.
export function weekLines(
  week: Period, counted: ExpenseRecord[] | null, trainingDays: ReadonlySet<string> | null, days: JournalDay[] | null,
): WeekLine[] {
  const lines: WeekLine[] = [];

  for (const unit of counted ? spendingUnits(counted, week).slice(0, MAX_UNITS) : []) {
    const summary = spendingSummary(counted ?? [], week, unit);
    const most = summary.rows[0];

    if (summary.total === "0" && summary.before === "0") continue;

    lines.push({
      id: "spent:" + unit, label: "Spent", value: summary.total === "0" ? `Nothing in ${unitName(unit) || "this unit"}` : money(summary.total, unit),
      notes: [
        summary.before === "0" ? "" : capital(changeText(summary.delta, unit, week.against)),
        summary.total !== "0" && summary.rows.filter((row) => row.current !== "0").length > 1 ? `Most on ${most.category}: ${money(most.current, unit)}` : "",
      ].filter(Boolean),
    });
  }

  const written = days?.filter((day) => day.count > 0).map((day) => day.date) ?? [];

  for (const [id, label, found] of [["trained", "Trained", [...(trainingDays ?? [])]], ["wrote", "Wrote", written]] as const) {
    const count = {
      now: found.filter((day) => within(day, week.from, week.to)).length,
      before: found.filter((day) => within(day, week.beforeFrom, week.beforeTo)).length,
    };

    if (count.now + count.before > 0) {
      lines.push({ id, label, value: count.now ? plural(count.now, "day", "days") : "No day", notes: [capital(daysChange(count, week))].filter(Boolean) });
    }
  }

  const mood = days ? moodBetween(days, week.from, week.to) : null;

  if (days && mood?.mood != null && mood.days >= MIN_MOOD_DAYS) {
    const before = moodBetween(days, week.beforeFrom, week.beforeTo);
    const difference = before.mood === null || before.days < MIN_MOOD_DAYS ? null : mood.mood - before.mood;

    lines.push({
      id: "mood", label: "Mood", value: `${mood.mood.toFixed(1)} of 5`,
      notes: [
        moodFor(mood.mood)?.label ?? "",
        difference === null ? "" : Math.abs(difference) < MOOD_STEP ? "About the same as the week before" : `${difference > 0 ? "Better" : "Lower"} than the week before`,
      ].filter(Boolean),
    });
  }

  return lines;
}
