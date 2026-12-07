import type { ExpenseTotal } from "../types";
import { formatAmount } from "../services/expenseText";

// The totals as the server added them up from the saved records: the browser
// only formats them.
export function ExpenseTotals({ totals, label }: { totals: ExpenseTotal[] | null; label: string }) {
  return (
    <section className="journal-card expense-totals" aria-label="Totals">
      <div className="journal-card-head"><h2>Totals</h2><span>{label}</span></div>
      {totals === null ? (
        <p className="journal-empty">Loading…</p>
      ) : totals.length === 0 ? (
        <p className="journal-empty">No records in this range.</p>
      ) : (
        <ul className="expense-total-list">
          {totals.map((line) => (
            <li key={line.category + "\u0000" + line.unit}>
              <span>{line.category}</span>
              <strong>{formatAmount(line.total) + (line.unit ? " " + line.unit : "")}</strong>
              <span>{line.count === 1 ? "1 record" : line.count + " records"}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
