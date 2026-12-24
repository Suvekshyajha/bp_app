import { useState, type KeyboardEvent, type PointerEvent } from "react";
import { shortDay } from "../../services/insightsPeriod";
import { roundTop, type DayPoint } from "../../services/insightsSpending";
import { money } from "../../services/insightsSummary";
import { HowWorked } from "./HowWorked";

const HEIGHT = 200;

const rounded = (value: number) => String(value >= 10 ? Math.round(value) : Math.round(value * 100) / 100);

// The running total of the month, up to today, over the whole of the month before. Point at it, or use the arrow
// keys, to read a day.
export function SpendingLine({ now, before, unit, nowName, beforeName, perDay }: {
  now: DayPoint[];
  before: DayPoint[];
  unit: string;
  nowName: string;
  beforeName: string;
  perDay: number;
}) {
  const [at, setAt] = useState<number | null>(null);
  const length = Math.max(31, before.length, now.length);
  const compared = before.some((point) => point.total !== "0");
  const top = roundTop(Math.max(Number(now.at(-1)?.cumulative ?? 0), compared ? Number(before.at(-1)?.cumulative ?? 0) : 0));
  const x = (index: number) => (100 * index) / (length - 1);
  const y = (amount: string) => HEIGHT - (HEIGHT * Number(amount)) / top;
  const line = (points: DayPoint[]) => points.map((point, index) => `${x(index)},${y(point.cumulative)}`).join(" ");
  const last = now.length - 1;
  const spentDays = now.filter((point) => point.total !== "0");

  const point = (event: PointerEvent<HTMLDivElement>) => {
    const box = event.currentTarget.getBoundingClientRect();

    if (box.width) setAt(Math.min(length - 1, Math.max(0, Math.round(((event.clientX - box.left) / box.width) * (length - 1)))));
  };
  const key = (event: KeyboardEvent) => {
    const step = event.key === "ArrowRight" ? 1 : event.key === "ArrowLeft" ? -1 : 0;

    if (!step) return;
    event.preventDefault();
    setAt((index) => Math.min(length - 1, Math.max(0, index === null ? last : index + step)));
  };

  return (
    <div className="insights-part">
      <p className="insights-key">
        <span><i className="is-now" aria-hidden="true" /> {nowName}</span>
        {compared && <span><i className="is-before" aria-hidden="true" /> {beforeName}</span>}
      </p>

      <div className="insights-chart">
        <div className="insights-axis" aria-hidden="true">
          <span>{money(rounded(top), unit)}</span><span>{money(rounded(top / 2), "")}</span><span>0</span>
        </div>
        <div
          className="insights-plot"
          role="group"
          tabIndex={0}
          aria-label={`Spending through ${nowName}: ${money(now[last]?.cumulative ?? "0", unit)} in all. Arrow keys read a day.`}
          onPointerMove={point}
          onPointerDown={point}
          onPointerLeave={() => setAt(null)}
          onKeyDown={key}
          onBlur={() => setAt(null)}
        >
          <svg viewBox={`0 0 100 ${HEIGHT}`} preserveAspectRatio="none" aria-hidden="true">
            {[0, HEIGHT / 2, HEIGHT].map((level) => <line key={level} className="insights-grid-line" x1="0" x2="100" y1={level} y2={level} />)}
            {compared && <polyline className="is-before" points={line(before)} />}
            <polyline className="is-now" points={line(now)} />
            {at !== null && <line className="insights-cross" x1={x(at)} x2={x(at)} y1="0" y2={HEIGHT} />}
          </svg>
          {last >= 0 && <i className="insights-end" style={{ left: x(last) + "%", top: y(now[last].cumulative) }} aria-hidden="true" />}
          {at !== null && (
            <div className={"insights-tip" + (at > length / 2 ? " is-left" : "")} style={{ left: x(at) + "%" }} role="status">
              <strong>Day {at + 1}</strong>
              {now[at] && <span>{nowName}: {money(now[at].cumulative, unit)}</span>}
              {compared && before[at] && <span>{beforeName}: {money(before[at].cumulative, unit)}</span>}
            </div>
          )}
        </div>
        <div className="insights-days" aria-hidden="true">
          {[1, 8, 15, 22, 29].map((day) => <span key={day} style={{ left: x(day - 1) + "%" }}>{day}</span>)}
        </div>
      </div>

      <p className="insights-quiet">That is about {money(rounded(perDay), unit)} a day.</p>

      <details className="insights-how">
        <summary>See the numbers</summary>
        <table aria-label="Spending by day">
          <thead><tr><th scope="col">Day</th><th scope="col">Spent</th><th scope="col">Total so far</th></tr></thead>
          <tbody>
            {spentDays.map((entry) => (
              <tr key={entry.day}>
                <th scope="row">{shortDay(entry.day)}</th>
                <td>{money(entry.total, unit)}</td>
                <td>{money(entry.cumulative, unit)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
      <HowWorked>
        Each point is everything spent from the 1st up to that day. In the current month the line stops at today: it does not guess the
        rest. The amount a day is the total divided by every day covered, days without spending too.
      </HowWorked>
    </div>
  );
}
