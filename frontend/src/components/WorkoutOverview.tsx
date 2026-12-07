import { useState } from "react";
import type { ExpenseRecord } from "../types";
import { formatAmount } from "../services/expenseText";
import { monthGrid, monthOf, shiftMonth, streaks, type Month } from "../services/journalStats";
import { readableDate } from "../services/journalText";
import { monthSummary, personalBests, trainingDays, weekStart, weekStreak, workoutRhythm } from "../services/workoutStats";

const WEEKDAYS = Array.from({ length: 7 }, (_, i) =>
  new Date(2024, 0, 1 + i).toLocaleDateString(undefined, { weekday: "short" }),
);
const GOALS = [1, 2, 3, 4, 5, 6, 7];

const plural = (count: number, one: string, many: string) => (count === 1 ? one : many);

// Training at a glance, worked out from the records of the last twelve months:
// days in a row, weeks that reached the goal, a calendar, the month in numbers
// and the best of each exercise. Nothing here scolds: a rest day or a short week
// never reads as a lost streak.
export function WorkoutOverview({
  records, capped, today, since, goal, onGoal, onPickDay,
}: {
  records: ExpenseRecord[] | null;
  capped: boolean; // only the newest records were read
  today: string;
  since: string; // the first day the records cover (YYYY-MM-DD)
  goal: number; // workout days wanted per week
  onGoal: (days: number) => void;
  onPickDay: (day: string) => void; // a day with workouts was clicked: show just that day
}) {
  const [shown, setShown] = useState<Month>(() => monthOf(today));

  if (records === null) {
    return (
      <section className="journal-card" aria-label="Your training">
        <div className="journal-card-head"><h2>Your training</h2></div>
        <p className="journal-empty">Loading…</p>
      </section>
    );
  }

  const days = trainingDays(records);
  const rhythm = streaks(days, today);
  const weeks = weekStreak(days, goal, today);
  const thisWeek = weekStart(today);
  const daysThisWeek = [...days].filter((day) => weekStart(day) === thisWeek).length;
  const monthKey = `${shown.year}-${String(shown.month + 1).padStart(2, "0")}`;
  const summary = monthSummary(records, monthKey);
  const bests = personalBests(records);
  const title = new Date(shown.year, shown.month, 1).toLocaleDateString(undefined, { month: "long", year: "numeric" });
  const perDay = new Map<string, number>();
  for (const record of records) perDay.set(record.entryDate, (perDay.get(record.entryDate) ?? 0) + 1);

  const first = monthOf(since);
  const atStart = shown.year < first.year || (shown.year === first.year && shown.month <= first.month);
  const isThisMonth = today.startsWith(monthKey);

  return (
    <section className="journal-card journal-month" aria-labelledby="workout-overview-title">
      <div className="journal-card-head">
        <h2 id="workout-overview-title">Your training</h2>
        <div className="cal-nav">
          <button type="button" className="doc-link" aria-label="Previous month" disabled={atStart}
            onClick={() => setShown(shiftMonth(shown, -1))}>‹</button>
          <strong aria-live="polite">{title}</strong>
          <button type="button" className="doc-link" aria-label="Next month" disabled={isThisMonth}
            onClick={() => setShown(shiftMonth(shown, 1))}>›</button>
        </div>
      </div>

      <div className="journal-month-body">
        <div className="cal" role="group" aria-label={"Calendar, " + title}>
          {WEEKDAYS.map((name) => <span className="cal-weekday" key={name} aria-hidden="true">{name}</span>)}
          {monthGrid(shown).flat().map((day, index) => {
            if (!day) return <span className="cal-blank" key={"blank-" + index} />;

            const count = perDay.get(day) ?? 0;

            return (
              <button
                key={day}
                type="button"
                disabled={count === 0}
                aria-label={readableDate(day) + (count ? ", " + count + " " + plural(count, "workout", "workouts") : "")}
                className={"cal-day" + (count ? " has-entry" : "") + (day === today ? " is-today" : "")}
                onClick={() => onPickDay(day)}
              >
                {Number(day.slice(8))}
                {count > 0 && <span className="cal-dot" aria-hidden="true" />}
              </button>
            );
          })}
        </div>

        <div className="journal-month-side">
          <div className="rhythm" role="status">
            <strong>{workoutRhythm(rhythm.current, days.has(today))}</strong>
            {rhythm.longest >= 2 && <span>Longest run so far: {rhythm.longest} days.</span>}
            {weeks.current >= 1 && (
              <span>{weeks.current} {plural(weeks.current, "week", "weeks")} in a row with {goal} or more workout days.</span>
            )}
            <span>This week: {daysThisWeek} of {goal} workout days.</span>
            <label className="rhythm-goal">
              Weekly goal (days)
              <select value={goal} onChange={(event) => onGoal(Number(event.target.value))}>
                {GOALS.map((n) => <option key={n} value={n}>{n}</option>)}
              </select>
            </label>
          </div>

          <div className="workout-month">
            <h3>{isThisMonth ? "This month" : title}</h3>
            {summary.workouts === 0 ? (
              <p className="doc-hint">{isThisMonth ? "No workouts this month yet." : "No workouts this month."}</p>
            ) : (
              <>
                <p className="doc-hint">
                  {summary.workouts} {plural(summary.workouts, "workout", "workouts")} on {summary.days} {plural(summary.days, "day", "days")}.
                </p>
                <p className="workout-numbers">
                  {summary.minutes > 0 && <strong>{summary.minutes} min</strong>}
                  {summary.sets > 0 && <strong>{summary.sets} {plural(summary.sets, "set", "sets")}</strong>}
                  {summary.distance.map((line) => (
                    <strong key={line.unit}>{formatAmount(line.total) + (line.unit ? " " + line.unit : "")}</strong>
                  ))}
                </p>
              </>
            )}
          </div>
        </div>
      </div>

      {bests.length > 0 && (
        <div className="workout-bests" role="group" aria-label="Personal bests">
          <h3>Personal bests</h3>
          <ul>
            {bests.map((best) => (
              <li key={best.exercise + "|" + best.kind + "|" + best.text}>
                <span>{best.exercise}</span>
                <strong>{best.text}</strong>
                <time dateTime={best.day}>{readableDate(best.day)}</time>
              </li>
            ))}
          </ul>
        </div>
      )}

      {capped && <p className="journal-empty">Based on your newest records. Older ones are not counted here.</p>}
    </section>
  );
}
