import { useState } from "react";
import { shortDay } from "../../services/insightsPeriod";
import type { SpendingSummary } from "../../services/insightsSpending";
import { capital, money } from "../../services/insightsSummary";
import type { ExpenseRecord } from "../../types";

const FIRST = 6; // lines shown before "Show all"

const shareText = (share: number) => (share > 0 && share < 1 ? "under 1%" : Math.round(share) + "%");

function ShowAll({ all, count, what, onChange }: { all: boolean; count: number; what: string; onChange: (all: boolean) => void }) {
  if (count <= FIRST) return null;

  return (
    <button type="button" className="insights-more" aria-expanded={all} onClick={() => onChange(!all)}>
      {all ? "Show fewer" : `Show all ${count} ${what}`}
    </button>
  );
}

// Where the money went: one bar per category, as long as its part of the biggest one
export function SpendingCard({ summary, unit }: { summary: SpendingSummary; unit: string }) {
  const [all, setAll] = useState(false);
  const spent = summary.rows.filter((row) => row.current !== "0");
  const largest = Number(spent[0]?.current ?? 0);

  return (
    <>
      <ul className="insights-categories" aria-label="Spending by category">
        {(all ? spent : spent.slice(0, FIRST)).map((row) => (
          <li key={row.category}>
            <strong>{capital(row.category)}</strong>
            <span className="insights-amount">
              <b>{money(row.current, unit)}</b> {shareText(row.share)}
            </span>
            <span className="insights-bar" aria-hidden="true">
              <i style={{ width: (largest ? (100 * Number(row.current)) / largest : 0) + "%" }} />
            </span>
          </li>
        ))}
      </ul>
      <ShowAll all={all} count={spent.length} what="categories" onChange={setAll} />
    </>
  );
}

// What was spent, line by line: clearer than a chart while there are only a few days
export function EntryList({ entries }: { entries: ExpenseRecord[] }) {
  const [all, setAll] = useState(false);

  return (
    <>
      <ul className="insights-entries" aria-label="What you spent">
        {(all ? entries : entries.slice(0, FIRST)).map((entry) => (
          <li key={entry.id}>
            <span>{shortDay(entry.entryDate)}</span>
            <strong>{capital(entry.category)}</strong>
            <b>{money(entry.amount, entry.unit)}</b>
          </li>
        ))}
      </ul>
      <ShowAll all={all} count={entries.length} what="entries" onChange={setAll} />
    </>
  );
}
