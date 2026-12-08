import { useState } from "react";
import type { ExpenseTotal } from "../types";
import { addAmounts } from "../services/expenseMonths";
import { formatAmount } from "../services/expenseText";
import { UnitSwitch } from "./UnitSwitch";

// One colour for each of the eight largest categories (--cat-1 … --cat-8 in
// index.css); any beyond that are grey, never a repeat of an earlier colour.
const COLOURS = 8;

// The totals as the server added them up from the saved records: a donut of one
// unit, and every category in the legend.
export function ExpenseTotals({ totals, label }: { totals: ExpenseTotal[] | null; label: string }) {
  const [chosen, setChosen] = useState<string | null>(null);
  const units = [...new Set((totals ?? []).map((line) => line.unit))];
  const unit = chosen !== null && units.includes(chosen) ? chosen : (units[0] ?? "");
  const slices = (totals ?? []).filter((line) => line.unit === unit).sort((a, b) => Number(b.total) - Number(a.total));
  const sum = addAmounts(slices.map((line) => line.total));
  const colour = (line: ExpenseTotal) => {
    const place = slices.indexOf(line);
    if (place < 0) return "transparent"; // another unit: not in the chart
    return place < COLOURS ? `var(--cat-${place + 1})` : "var(--cat-rest)";
  };
  const shares = slices.map((line) => (Number(sum) ? (100 * Number(line.total)) / Number(sum) : 0));

  return (
    <section className="journal-card expense-totals" aria-label="Totals">
      <div className="journal-card-head"><h2>Category breakdown</h2><span>{label}</span></div>
      {totals === null ? (
        <p className="journal-empty">Loading…</p>
      ) : totals.length === 0 ? (
        <p className="journal-empty">No records in this range.</p>
      ) : (
        <>
          <UnitSwitch units={units} value={unit} onChange={setChosen} />
          <div className="tracker-donut">
            <svg viewBox="0 0 42 42" aria-hidden="true">
              {slices.map((line, index) => (
                <circle key={line.category} cx="21" cy="21" r="15.915" style={{ stroke: colour(line) }}
                  strokeDasharray={`${shares[index]} ${100 - shares[index]}`}
                  strokeDashoffset={25 - shares.slice(0, index).reduce((a, b) => a + b, 0)}>
                  <title>{line.category + ": " + formatAmount(line.total) + (unit ? " " + unit : "")}</title>
                </circle>
              ))}
            </svg>
            <div className="tracker-donut-center">
              <b>{formatAmount(sum)}</b>
              <small>{unit || "total"}</small>
            </div>
          </div>
          <ul className="expense-total-list">
            {[...totals].sort((a, b) => a.unit.localeCompare(b.unit) || Number(b.total) - Number(a.total)).map((line) => (
              <li key={line.category + "\u0000" + line.unit}>
                <span><i className="tracker-swatch" style={{ background: colour(line) }} aria-hidden="true" />{line.category}</span>
                <strong>{formatAmount(line.total) + (line.unit ? " " + line.unit : "")}</strong>
                <span>{line.count === 1 ? "1 record" : line.count + " records"}</span>
              </li>
            ))}
          </ul>
          {slices.length > COLOURS && <p className="tracker-stat">The {slices.length - COLOURS} smallest are shown in grey.</p>}
        </>
      )}
    </section>
  );
}
