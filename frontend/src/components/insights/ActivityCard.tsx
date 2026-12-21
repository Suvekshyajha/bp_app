import type { Load, RecordsWindow } from "../../pages/useInsightsData";
import { activityDays, activitySentence } from "../../services/insightsActivity";
import { monthGrid, type Month } from "../../services/journalStats";
import type { JournalDay, TrackerList } from "../../types";

const WEEKDAYS = Array.from({ length: 7 }, (_, i) => new Date(2024, 0, 1 + i).toLocaleDateString(undefined, { weekday: "short" }));

const labelFor = (day: string, trained: boolean, wrote: boolean) => {
  const spoken = new Date(Number(day.slice(0, 4)), Number(day.slice(5, 7)) - 1, Number(day.slice(8))).toLocaleDateString(undefined, {
    day: "numeric", month: "long",
  });
  const marks = [trained && "trained", wrote && "wrote"].filter(Boolean).join(", ");

  return `${spoken}: ${marks || "nothing recorded"}`;
};

// The days of the month on one calendar strip: a circle for a day trained, a square for a day written.
export function ActivityCard({
  lists, records, days, month,
}: { lists: Load<TrackerList[]>; records: Load<RecordsWindow>; days: Load<JournalDay[]>; month: Month }) {
  const training = lists.status === "error" || records.status === "error" ? "error"
    : lists.status === "ready" && records.status === "ready" ? "ready" : "loading";

  if (training === "loading" && days.status === "loading") return <p className="list-note">Loading…</p>;

  const workoutIds = new Set(lists.status === "ready" ? lists.data.filter((entry) => entry.kind === "workout").map((entry) => entry.id) : []);
  const month_ = activityDays(
    records.status === "ready" ? records.data.items : [],
    workoutIds,
    days.status === "ready" ? days.data : [],
    month,
  );
  const byDay = new Map(month_.map((entry) => [entry.day, entry]));
  const complete = training === "ready" && days.status === "ready";

  return (
    <div className="insights-activity">
      {training === "error" && <p className="error-message" role="alert">Training could not be loaded.</p>}
      {days.status === "error" && <p className="error-message" role="alert">Journal days could not be loaded.</p>}
      {training === "loading" && <p className="field-hint">Loading training…</p>}
      {days.status === "loading" && <p className="field-hint">Loading journal days…</p>}

      <div className="insights-weekdays" aria-hidden="true">{WEEKDAYS.map((name) => <span key={name}>{name}</span>)}</div>
      <ul className="insights-strip">
        {monthGrid(month).flat().map((day, index) => {
          if (day === null) return <li key={"gap" + index} className="is-empty" aria-hidden="true" />;

          const entry = byDay.get(day) ?? { day, trained: false, wrote: false };

          return (
            <li key={day} aria-label={labelFor(day, entry.trained, entry.wrote)}>
              <span className="insights-daynum" aria-hidden="true">{Number(day.slice(8))}</span>
              <span className="insights-marks" aria-hidden="true">
                {entry.trained && <i className="mark mark-trained" />}
                {entry.wrote && <i className="mark mark-wrote" />}
              </span>
            </li>
          );
        })}
      </ul>

      <p className="insights-legend" aria-hidden="true">
        <i className="mark mark-trained" /> <span>Trained</span>
        <i className="mark mark-wrote" /> <span>Wrote</span>
      </p>

      {complete && <p className="insights-sentence">{activitySentence(month_)}</p>}
    </div>
  );
}
