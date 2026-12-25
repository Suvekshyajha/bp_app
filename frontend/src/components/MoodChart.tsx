import type { JournalDay } from "../types";
import { readableDate } from "../services/journalText";
import { MOODS, averageMood, monthDays, moodFor, type Month } from "../services/journalStats";
import { MoodFace } from "./MoodFace";

const plural = (count: number, one: string) => `${count} ${one}${count === 1 ? "" : "s"}`;

// How each day of a month felt: a column per day, as high as its average on the scale of faces at the side. The colour
// is the one the calendar gives the same day.
export function MoodChart({ shown, title, days, selectedDay }: {
  shown: Month;
  title: string;
  days: JournalDay[];
  selectedDay: string | null;
}) {
  const byDay = new Map(days.filter((day) => day.mood).map((day) => [day.date, day]));
  const average = averageMood(days);

  if (average === null) return null;

  return (
    <div className="mood-chart-wrap">
      <h3 id="mood-chart-title">How you felt</h3>
      <div className="mood-chart">
        <div className="mood-chart-scale" aria-hidden="true">
          {[...MOODS].reverse().map((mood) => <span key={mood.value} title={mood.label}><MoodFace value={mood.value} /></span>)}
        </div>
        <ul aria-label={`Mood on each day of ${title}`}>
          {monthDays(shown).map((date, index) => {
            const day = byDay.get(date);
            const value = Math.min(day?.mood ?? 0, 5);
            const mood = moodFor(value);
            const spoken = mood ? `${readableDate(date)}: ${mood.label}${Number.isInteger(value) ? "" : `, ${value.toFixed(1)} of 5 on average`}` : "";

            return (
              <li key={date} className={selectedDay === date ? "is-selected" : undefined} title={spoken || undefined} aria-label={spoken || undefined} aria-hidden={mood ? undefined : true}>
                {mood && <span className={"mood-bar mood-" + mood.value} style={{ height: 20 * value + "%" }} aria-hidden="true" />}
                {index % 5 === 0 && index < 30 && <small aria-hidden="true">{index + 1}</small>}
              </li>
            );
          })}
        </ul>
      </div>
      <p className="doc-hint">
        Average: {moodFor(average)?.label} ({average.toFixed(1)} of 5) · {plural(byDay.size, "day")} with a mood.
        {[...byDay.values()].some((day) => day.count > 1) && " A day with several entries shows their average."}
      </p>
    </div>
  );
}
