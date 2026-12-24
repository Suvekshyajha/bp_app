import { CLEAR, moodSplit, weekdayMood, weeklyMood } from "../../services/insightsMood";
import { shortDay } from "../../services/insightsPeriod";
import { MOODS } from "../../services/journalStats";
import type { JournalDay } from "../../types";
import { HowWorked } from "./HowWorked";

const weekdayName = (weekday: number) => new Date(2024, 0, 1 + weekday).toLocaleDateString(undefined, { weekday: "long" }); // 1 Jan 2024 is a Monday

// The average mood of each week on its 1 to 5 scale. The sentences under it appear only when there are enough days
// and the difference is clear, and say "tends to": two things that go together need not cause each other.
export function MoodCard({ days, trainingDays }: { days: JournalDay[]; trainingDays: ReadonlySet<string> | null }) {
  const weeks = weeklyMood(days);
  const split = trainingDays ? moodSplit(days, trainingDays) : null;
  const { best, lowest } = weekdayMood(days);
  const found: string[] = [];

  if (split?.enough && split.trained !== null && split.other !== null && Math.abs(split.trained - split.other) >= CLEAR) {
    found.push(`Your mood tends to be ${split.trained > split.other ? "better" : "lower"} on days you train: ${split.trained.toFixed(1)} against ${split.other.toFixed(1)}.`);
  }

  if (best && lowest && best.mood - lowest.mood >= CLEAR) {
    found.push(`${weekdayName(best.weekday)} tends to be your best day (${best.mood.toFixed(1)}) and ${weekdayName(lowest.weekday)} your lowest (${lowest.mood.toFixed(1)}).`);
  }

  return (
    <div className="insights-part">
      {weeks.length < 2 ? (
        <p className="insights-quiet">The chart starts after two weeks with a mood on at least two days each.</p>
      ) : (
        <div className="insights-mood">
          <div className="insights-mood-scale" aria-hidden="true">
            {[...MOODS].reverse().map((mood) => <span key={mood.value}>{mood.emoji} <em>{mood.label}</em></span>)}
          </div>
          <ul aria-label="Average mood by week">
            {weeks.map((week, index) => {
              const spoken = `Week of ${shortDay(week.week)}: ${week.mood === null ? "too few days" : `${week.mood.toFixed(1)} of 5, from ${week.days} days`}`;

              return (
                <li key={week.week} aria-label={spoken} title={spoken}>
                  {week.mood !== null && (
                    <span className="insights-dot" style={{ bottom: 25 * (week.mood - 1) + "%" }} aria-hidden="true"><b>{week.mood.toFixed(1)}</b></span>
                  )}
                  {(weeks.length <= 5 || index % 4 === 0) && <small aria-hidden="true">{shortDay(week.week)}</small>}
                </li>
              );
            })}
          </ul>
        </div>
      )}

      {found.map((line) => <p key={line} className="insights-line">{line}</p>)}

      <HowWorked>
        The average of the moods in your journal, from 1 (very low) to 5 (great), for each week of the 90 days up to the end of the month. A
        pattern is mentioned only when enough days show it and the difference is at least half a step.
      </HowWorked>
    </div>
  );
}
