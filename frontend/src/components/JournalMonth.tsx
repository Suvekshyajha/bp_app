import type { JournalDay } from "../types";
import { readableDate } from "../services/journalText";
import {
  averageMood, monthGrid, moodFor, rhythmSentence, shiftMonth, streaks, type Month,
} from "../services/journalStats";

type Status = "loading" | "ready" | "error";

const WEEKDAYS = Array.from({ length: 7 }, (_, i) =>
  new Date(2024, 0, 1 + i).toLocaleDateString(undefined, { weekday: "short" }),
);
const MOOD_FACES = ["", "😞", "🙁", "😐", "🙂", "😄"];

// A month at a glance: a dot on each day that has entries, how the days felt,
// and a gentle count of days in a row. Nothing here asks the user to write.
export function JournalMonth({
  shown, onShown, today, days, status, streakDays, selectedDay, onSelectDay,
}: {
  shown: Month;
  onShown: (month: Month) => void;
  today: string;
  days: JournalDay[];
  status: Status;
  streakDays: ReadonlySet<string> | null;
  selectedDay: string | null;
  onSelectDay: (day: string | null) => void;
}) {
  const byDay = new Map(days.map((d) => [d.date, d]));
  const weeks = monthGrid(shown);
  const title = new Date(shown.year, shown.month, 1).toLocaleDateString(undefined, { month: "long", year: "numeric" });
  const isThisMonth = today.startsWith(`${shown.year}-${String(shown.month + 1).padStart(2, "0")}`);
  const entries = days.reduce((sum, d) => sum + d.count, 0);
  const average = averageMood(days);
  const averageFace = moodFor(average);
  const rhythm = streakDays ? streaks(streakDays, today) : null;
  const lastDay = new Date(shown.year, shown.month + 1, 0).getDate();
  const moodDays = days.filter((d) => d.mood);

  return (
    <section className="journal-card journal-month" aria-labelledby="journal-month-title">
      <div className="journal-card-head">
        <h2 id="journal-month-title">Your month</h2>
        <div className="cal-nav">
          <button type="button" className="doc-link" aria-label="Previous month" onClick={() => onShown(shiftMonth(shown, -1))}>‹</button>
          <strong aria-live="polite">{title}</strong>
          <button type="button" className="doc-link" aria-label="Next month" onClick={() => onShown(shiftMonth(shown, 1))}>›</button>
          {!isThisMonth && (
            <button
              type="button"
              className="doc-link"
              onClick={() => onShown({ year: Number(today.slice(0, 4)), month: Number(today.slice(5, 7)) - 1 })}
            >
              Today
            </button>
          )}
        </div>
      </div>

      <div className="journal-month-body">
        <div className="cal" role="group" aria-label={"Calendar, " + title}>
          {WEEKDAYS.map((name) => <span className="cal-weekday" key={name} aria-hidden="true">{name}</span>)}
          {weeks.flat().map((day, index) => {
            if (!day) return <span className="cal-blank" key={"blank-" + index} />;

            const info = byDay.get(day);
            const mood = moodFor(info?.mood);
            const label =
              readableDate(day) +
              (info ? ", " + (info.count === 1 ? "1 entry" : info.count + " entries") : "") +
              (mood ? ", mood " + mood.label.toLowerCase() : "");

            return (
              <button
                key={day}
                type="button"
                aria-label={label}
                aria-pressed={selectedDay === day}
                disabled={!info}
                className={
                  "cal-day" + (info ? " has-entry" : "") + (day === today ? " is-today" : "") +
                  (selectedDay === day ? " is-selected" : "") + (mood ? " mood-" + mood.value : "")
                }
                onClick={() => onSelectDay(selectedDay === day ? null : day)}
              >
                {Number(day.slice(8))}
                {info && <span className="cal-dot" aria-hidden="true" />}
              </button>
            );
          })}
        </div>

        <div className="journal-month-side">
          <div className="rhythm" role="status">
            <strong>{rhythm ? rhythmSentence(rhythm.current, streakDays?.has(today) ?? false) : "…"}</strong>
            {rhythm && rhythm.longest >= 2 && <span>Longest run so far: {rhythm.longest} days.</span>}
            <span>
              {status === "ready"
                ? entries
                  ? `This month: ${entries === 1 ? "1 entry" : entries + " entries"} on ${days.length === 1 ? "1 day" : days.length + " days"}.`
                  : "Nothing written this month yet."
                : status === "error" ? "Could not load this month." : "Loading…"}
            </span>
          </div>

          <div className="mood-chart-wrap">
            <h3>How you felt</h3>
            {status === "ready" && moodDays.length > 0 ? (
              <>
                <svg
                  className="mood-chart"
                  viewBox={`0 0 ${lastDay * 10} 60`}
                  role="img"
                  aria-label={`Mood on each day of ${title}. Average: ${averageFace?.label ?? "none"}.`}
                  preserveAspectRatio="none"
                >
                  {moodDays.map((d) => {
                    const high = Math.round(d.mood ?? 0);
                    return (
                      <rect
                        key={d.date}
                        className={"mood-bar mood-" + high}
                        x={(Number(d.date.slice(8)) - 1) * 10 + 1}
                        y={60 - high * 11}
                        width={8}
                        height={high * 11}
                        rx={2}
                      />
                    );
                  })}
                </svg>
                <p className="doc-hint">
                  Average {averageFace ? MOOD_FACES[averageFace.value] + " " + averageFace.label : ""} · {moodDays.length === 1 ? "1 day" : moodDays.length + " days"} with a mood
                </p>
              </>
            ) : (
              <p className="doc-hint">
                {status === "ready" ? "Add a mood to your entries to see how you felt." : " "}
              </p>
            )}
          </div>
        </div>
      </div>
    </section>
  );
}
