import { useState } from "react";
import { monthsBack, type MonthTotal } from "../services/expenseMonths";
import { formatAmount } from "../services/expenseText";
import { UnitSwitch } from "./UnitSwitch";

const monthDate = (month: string) => new Date(Number(month.slice(0, 4)), Number(month.slice(5, 7)) - 1, 1);

// The last twelve months as columns, oldest first. Pointing at (or tabbing to) a
// month shows its exact totals. A month with nothing recorded has no column.
export function ExpenseMonths({ months, capped }: { months: MonthTotal[] | null; capped: boolean }) {
  const [chosen, setChosen] = useState<string | null>(null);
  const units = [...new Set((months ?? []).flatMap((entry) => entry.totals.map((line) => line.unit)))].sort();
  const unit = chosen !== null && units.includes(chosen) ? chosen : (units[0] ?? "");
  const amountOf = (entry?: MonthTotal) => Number(entry?.totals.find((line) => line.unit === unit)?.total ?? 0);
  const largest = Math.max(0, ...(months ?? []).map(amountOf));
  const axis = Array.from({ length: 12 }, (_, i) => monthsBack(new Date(), 11 - i).slice(0, 7));

  return (
    <section className="journal-card expense-months" aria-label="By month">
      <div className="journal-card-head"><h2>Monthly spending overview</h2><span>last 12 months</span></div>
      {months === null ? (
        <p className="journal-empty">Loading…</p>
      ) : months.length === 0 ? (
        <p className="journal-empty">Nothing recorded in the last 12 months.</p>
      ) : (
        <>
          <UnitSwitch units={units} value={unit} onChange={setChosen} />
          <ul className="tracker-chart">
            {axis.map((month) => {
              const entry = months.find((item) => item.month === month);

              return (
                <li key={month} tabIndex={entry ? 0 : undefined}>
                  <div className="tracker-column">
                    {entry && <i style={{ height: (largest ? (100 * amountOf(entry)) / largest : 0) + "%" }} aria-hidden="true" />}
                  </div>
                  <span aria-hidden={entry ? "true" : undefined}>{monthDate(month).toLocaleDateString(undefined, { month: "short" })}</span>
                  {entry && (
                    <div className="tracker-tip">
                      <span>{monthDate(month).toLocaleDateString(undefined, { month: "long", year: "numeric" })}</span>
                      <strong>
                        {entry.totals.map((line) => formatAmount(line.total) + (line.unit ? " " + line.unit : "")).join(", ")}
                      </strong>
                      <span>{entry.count === 1 ? "1 record" : entry.count + " records"}</span>
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
        </>
      )}
      {capped && <p className="journal-empty">Only the newest 1000 records are counted here.</p>}
    </section>
  );
}
