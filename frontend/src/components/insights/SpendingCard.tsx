import { useState } from "react";
import type { Load, RecordsWindow } from "../../pages/useInsightsData";
import { addAmounts } from "../../services/expenseMonths";
import { formatAmount } from "../../services/expenseText";
import { categoryComparison, dailySpending, spendingUnits } from "../../services/insightsSpending";
import { shiftMonth, type Month } from "../../services/journalStats";
import { monthName } from "../../services/monthLabel";
import type { TrackerList } from "../../types";
import { UnitSwitch } from "../UnitSwitch";

const money = (amount: string, unit: string) => formatAmount(amount) + (unit ? " " + unit : "");
const signed = (delta: string, unit: string) =>
  delta === "0" ? "no change" : (delta.startsWith("-") ? "−" : "+") + money(delta.replace("-", ""), unit);
const shortDay = (day: string) =>
  new Date(Number(day.slice(0, 4)), Number(day.slice(5, 7)) - 1, Number(day.slice(8))).toLocaleDateString(undefined, { day: "numeric", month: "short" });

// This month against last month by category, and the running total day by day, one unit at a time.
export function SpendingCard({ lists, records, month }: { lists: Load<TrackerList[]>; records: Load<RecordsWindow>; month: Month }) {
  const [chosen, setChosen] = useState<string | null>(null);

  if (lists.status === "error" || records.status === "error") {
    return <p className="error-message" role="alert">Spending could not be loaded.</p>;
  }

  if (lists.status === "loading" || records.status === "loading") return <p className="list-note">Loading spending…</p>;

  const now = monthName(month);
  const before = monthName(shiftMonth(month, -1));
  const ids = new Set(lists.data.filter((entry) => entry.kind === "spending").map((entry) => entry.id));
  const items = records.data.items;
  const units = spendingUnits(items, ids, month);

  if (units.length === 0) return <p className="list-note">No spending recorded for {now} or {before}.</p>;

  const unit = chosen !== null && units.includes(chosen) ? chosen : units[0];
  const rows = categoryComparison(items, ids, month, unit);
  const thisTotal = addAmounts(rows.map((row) => row.current));
  const lastTotal = addAmounts(rows.map((row) => row.previous));
  const largest = Math.max(0, ...rows.flatMap((row) => [Number(row.current), Number(row.previous)]));
  const width = (amount: string) => (largest ? (100 * Number(amount)) / largest : 0) + "%";

  const days = dailySpending(items, ids, month, unit);
  const spentDays = days.filter((point) => point.total !== "0");
  const top = Math.max(0, ...days.map((point) => Number(point.cumulative)));
  const x = (index: number) => 2 + (296 * index) / Math.max(1, days.length - 1);
  const y = (cumulative: string) => 86 - (top ? (78 * Number(cumulative)) / top : 0);

  return (
    <div className="insights-spending">
      <UnitSwitch units={units} value={unit} onChange={setChosen} />

      <p className="insights-totals">
        <span>{now}: {money(thisTotal, unit)}</span>
        <span>{before}: {money(lastTotal, unit)}</span>
      </p>

      <ul className="insights-categories" aria-label="Spending by category">
        {rows.map((row) => (
          <li key={row.category}>
            <span className="insights-cat">{row.category}</span>
            <span className="insights-bars" aria-hidden="true">
              <i className="is-now" style={{ width: width(row.current) }} />
              <i className="is-before" style={{ width: width(row.previous) }} />
            </span>
            <span className="insights-nums">
              <b>{money(row.current, unit)}</b>
              <small>{money(row.previous, unit)} last month</small>
              <em className={row.delta.startsWith("-") ? "is-down" : undefined}>{signed(row.delta, unit)}</em>
            </span>
          </li>
        ))}
      </ul>

      {thisTotal === "0" ? (
        <p className="list-note">Nothing spent in {now} yet.</p>
      ) : (
        <>
          <p className="insights-sub">Running total, day by day</p>
          <svg
            className="insights-line"
            viewBox="0 0 300 90"
            preserveAspectRatio="none"
            role="img"
            aria-label={`Spending day by day in ${now}: ${money(thisTotal, unit)} in total`}
          >
            <line x1="2" y1="86" x2="298" y2="86" className="insights-axis" />
            <polyline fill="none" vectorEffect="non-scaling-stroke" points={days.map((point, index) => `${x(index)},${y(point.cumulative)}`).join(" ")} />
          </svg>
          <p className="insights-ends" aria-hidden="true"><span>{shortDay(days[0].day)}</span><span>{shortDay(days[days.length - 1].day)}</span></p>

          <table className="sr-only" aria-label="Spending by day, text version">
            <thead><tr><th scope="col">Day</th><th scope="col">Spent</th><th scope="col">Running total</th></tr></thead>
            <tbody>
              {spentDays.map((point) => (
                <tr key={point.day}>
                  <th scope="row">{shortDay(point.day)}</th>
                  <td>{money(point.total, unit)}</td>
                  <td>{money(point.cumulative, unit)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}

      {records.data.capped && <p className="field-hint">Only the newest 1000 records were read, so older months may be missing.</p>}
    </div>
  );
}
