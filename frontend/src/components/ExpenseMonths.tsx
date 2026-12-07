import type { MonthTotal } from "../services/expenseMonths";
import { formatAmount } from "../services/expenseText";

const monthName = (month: string) =>
  new Date(Number(month.slice(0, 4)), Number(month.slice(5, 7)) - 1, 1).toLocaleDateString(undefined, {
    month: "long",
    year: "numeric",
  });

// What was recorded in each of the last twelve months, one total per unit.
export function ExpenseMonths({ months, capped }: { months: MonthTotal[] | null; capped: boolean }) {
  return (
    <section className="journal-card expense-months" aria-label="By month">
      <div className="journal-card-head"><h2>By month</h2><span>last 12 months</span></div>
      {months === null ? (
        <p className="journal-empty">Loading…</p>
      ) : months.length === 0 ? (
        <p className="journal-empty">Nothing recorded in the last 12 months.</p>
      ) : (
        <ul className="expense-total-list">
          {months.map((entry) => (
            <li key={entry.month}>
              <span>{monthName(entry.month)}</span>
              <strong>
                {entry.totals.map((line) => formatAmount(line.total) + (line.unit ? " " + line.unit : "")).join(", ")}
              </strong>
              <span>{entry.count === 1 ? "1 record" : entry.count + " records"}</span>
            </li>
          ))}
        </ul>
      )}
      {capped && <p className="journal-empty">Only the newest 1000 records are counted here.</p>}
    </section>
  );
}
