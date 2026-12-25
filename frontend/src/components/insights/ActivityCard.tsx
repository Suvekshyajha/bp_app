import { activityDays } from "../../services/insightsActivity";
import { shortDay } from "../../services/insightsPeriod";
import { monthGrid, type Month } from "../../services/journalStats";
import type { ExpenseRecord, JournalDay } from "../../types";

const WEEKDAYS = Array.from({ length: 7 }, (_, i) => new Date(2024, 0, 1 + i).toLocaleDateString(undefined, { weekday: "short" }));

const labelFor = (day: string, trained: boolean, wrote: boolean, future: boolean) => {
  const spoken = new Date(Number(day.slice(0, 4)), Number(day.slice(5, 7)) - 1, Number(day.slice(8))).toLocaleDateString(undefined, {
    day: "numeric", month: "long",
  });
  const marks = [trained && "trained", wrote && "wrote"].filter(Boolean).join(", ");

  return `${spoken}: ${marks || (future ? "still to come" : "nothing recorded")}`;
};

const MIN_MARKED = 3; // days with a mark before a whole calendar says more than their dates

// The month as a calendar: a circle on a day trained, a square on a day written. `workoutIds` or `days` is null
// when that part is not used or could not be read.
export function ActivityCard({ records, workoutIds, days, month, today }: {
  records: ExpenseRecord[];
  workoutIds: ReadonlySet<string> | null;
  days: JournalDay[] | null;
  month: Month;
  today: string;
}) {
  const byDay = new Map(activityDays(records, workoutIds ?? new Set(), days ?? [], month).map((entry) => [entry.day, entry]));

  const marked = [...byDay.values()].filter((entry) => entry.trained || entry.wrote).map((entry) => shortDay(entry.day));

  if (marked.length < MIN_MARKED) return marked.length > 0 ? <p className="insights-quiet">On {marked.join(" and ")}.</p> : null;

  return (
    <div className="insights-part">
      <p className="insights-legend" aria-hidden="true">
        {workoutIds && <span><i className="mark mark-trained" /> Trained</span>}
        {days && <span><i className="mark mark-wrote" /> Wrote</span>}
      </p>
      <div className="insights-calendar">
        <div className="insights-weekdays" aria-hidden="true">{WEEKDAYS.map((name) => <span key={name}>{name}</span>)}</div>
        <ul className="insights-strip" aria-label="Days of the month">
          {monthGrid(month).flat().map((day, index) => {
            if (day === null) return <li key={"gap" + index} className="is-empty" aria-hidden="true" />;

            const { trained, wrote } = byDay.get(day) ?? { trained: false, wrote: false };
            const state = [trained || wrote ? "is-active" : "", day > today ? "is-future" : "", day === today ? "is-today" : ""];

            return (
              <li key={day} className={state.filter(Boolean).join(" ")} aria-label={labelFor(day, trained, wrote, day > today)}>
                <span aria-hidden="true">{Number(day.slice(8))}</span>
                <span className="insights-marks" aria-hidden="true">
                  {trained && <i className="mark mark-trained" />}
                  {wrote && <i className="mark mark-wrote" />}
                </span>
              </li>
            );
          })}
        </ul>
      </div>
    </div>
  );
}
