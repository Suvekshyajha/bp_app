import type { Load, RecordsWindow } from "../../pages/useInsightsData";
import { MIN_MOOD_DAYS, MIN_PER_SIDE, moodSplit, weekdayMood } from "../../services/insightsMood";
import type { Month } from "../../services/journalStats";
import { monthName } from "../../services/monthLabel";
import type { JournalDay, TrackerList } from "../../types";

const weekdayName = (weekday: number) => new Date(2024, 0, 1 + weekday).toLocaleDateString(undefined, { weekday: "long" }); // 1 Jan 2024 is a Monday

// How the user's mood sits with training and with the days of the week, over the 90 days up to the end of the
// month. It says "tends to" and shows nothing until there are enough days to mean something.
export function MoodCard({
  lists, records, days, month,
}: { lists: Load<TrackerList[]>; records: Load<RecordsWindow>; days: Load<JournalDay[]>; month: Month }) {
  if (days.status === "error") return <p className="error-message" role="alert">Mood could not be loaded.</p>;
  if (days.status === "loading") return <p className="list-note">Loading mood…</p>;

  const failed = lists.status === "error" || records.status === "error";
  const waiting = !failed && (lists.status === "loading" || records.status === "loading");
  const workoutIds = lists.status === "ready" ? new Set(lists.data.filter((entry) => entry.kind === "workout").map((entry) => entry.id)) : new Set<string>();

  let split: ReturnType<typeof moodSplit> | null = null;

  if (lists.status === "ready" && records.status === "ready" && workoutIds.size > 0) {
    const trainingDays = new Set(
      records.data.items.filter((r) => r.listId !== undefined && workoutIds.has(r.listId)).map((r) => r.entryDate),
    );

    split = moodSplit(days.data, trainingDays);
  }

  const weekdays = weekdayMood(days.data);

  return (
    <div className="insights-mood">
      {failed && <p className="error-message" role="alert">Training could not be loaded.</p>}
      {waiting && <p className="field-hint">Loading training…</p>}
      {lists.status === "ready" && workoutIds.size === 0 && (
        <p className="list-note">Add a workout list in the Tracker to compare training days with your mood.</p>
      )}

      {split && (
        <p className="insights-sentence">
          {split.enough
            ? `On days you trained, your mood tends to be ${(split.trained ?? 0).toFixed(1)}; on other days ${(split.other ?? 0).toFixed(1)}.`
            : split.trainedDays + split.otherDays < MIN_MOOD_DAYS
              ? `Not enough days with a mood yet: ${split.trainedDays + split.otherDays} of ${MIN_MOOD_DAYS} so far.`
              : `Not enough training days with a mood yet to compare: it needs ${MIN_PER_SIDE} on each side.`}
        </p>
      )}

      {weekdays.best && weekdays.lowest && (
        <p className="insights-sentence">
          {`Your best weekday tends to be ${weekdayName(weekdays.best.weekday)} (${weekdays.best.mood.toFixed(1)}) and your lowest ${weekdayName(weekdays.lowest.weekday)} (${weekdays.lowest.mood.toFixed(1)}).`}
        </p>
      )}

      <p className="field-hint">Looks at the 90 days up to the end of {monthName(month)}.</p>
    </div>
  );
}
