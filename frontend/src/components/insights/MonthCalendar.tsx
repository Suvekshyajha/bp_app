import { useRef, useState, type KeyboardEvent } from "react";
import type { ActivityDay } from "../../services/insightsActivity";
import { longDay } from "../../services/insightsPeriod";
import { addDays, monthGrid, type Month } from "../../services/journalStats";

const WEEKDAYS = Array.from({ length: 7 }, (_, i) => new Date(2024, 0, 1 + i).toLocaleDateString(undefined, { weekday: "short" }));
const STEPS: Record<string, number> = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 };

const labelFor = ({ day, spent, trained, wrote }: ActivityDay, complete: boolean) =>
  `${longDay(day)}: ${[spent && "spent money", trained && "trained", wrote && "wrote"].filter(Boolean).join(", ") || (complete ? "nothing marked" : "not loaded")}`;

// The month, always whole: a diamond on a day with spending, a circle on a day trained, a square on a day written.
// Every day up to today can be chosen. The calendar is one stop for the Tab key; the arrow keys move inside it.
export function MonthCalendar({ days, month, today, selected, onSelect, complete = true }: {
  days: ActivityDay[];
  month: Month;
  today: string;
  selected: string | null;
  onSelect: (day: string) => void;
  complete?: boolean; // false: something failed to load, so no mark does not mean an empty day
}) {
  const grid = useRef<HTMLUListElement>(null);
  const [reached, setReached] = useState<string | null>(null); // the day the arrow keys are on
  const byDay = new Map(days.map((entry) => [entry.day, entry]));
  const first = days[0].day;
  const last = days[days.length - 1].day < today ? days[days.length - 1].day : today;
  const stop = reached ?? selected ?? last;

  const move = (event: KeyboardEvent) => {
    const to = event.key === "Home" ? first : event.key === "End" ? last : event.key in STEPS ? addDays(stop, STEPS[event.key]) : null;

    if (to === null) return;
    event.preventDefault();
    if (to < first || to > last) return;

    setReached(to);
    grid.current?.querySelector<HTMLButtonElement>(`[data-day="${to}"]`)?.focus();
  };

  return (
    <div>
      <p className="insights-legend">
        <span><i className="mark mark-spent" aria-hidden="true" /> Spent</span>
        <span><i className="mark mark-trained" aria-hidden="true" /> Trained</span>
        <span><i className="mark mark-wrote" aria-hidden="true" /> Wrote</span>
      </p>
      <div className="insights-weekdays" aria-hidden="true">{WEEKDAYS.map((name) => <span key={name}>{name}</span>)}</div>
      <ul className="insights-strip" aria-label="Days of the month" ref={grid} onKeyDown={move}>
        {monthGrid(month).flat().map((day, index) => {
          const entry = day === null ? undefined : byDay.get(day);

          if (!entry) return <li key={"gap" + index} aria-hidden="true" />;

          return (
            <li key={entry.day}>
              <button
                type="button" data-day={entry.day} disabled={entry.day > today} tabIndex={entry.day === stop ? 0 : -1}
                aria-label={labelFor(entry, complete)} aria-pressed={entry.day === selected} aria-current={entry.day === today ? "date" : undefined}
                onClick={() => { setReached(entry.day); onSelect(entry.day); }}
              >
                <span aria-hidden="true">{Number(entry.day.slice(8))}</span>
                <span className="insights-marks" aria-hidden="true">
                  {entry.spent && <i className="mark mark-spent" />}
                  {entry.trained && <i className="mark mark-trained" />}
                  {entry.wrote && <i className="mark mark-wrote" />}
                </span>
              </button>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
