import { useState } from "react";
import type { Period } from "../../services/insightsPeriod";
import type { SpendingSummary } from "../../services/insightsSpending";
import { capital, changeText, money } from "../../services/insightsSummary";
import { HowWorked } from "./HowWorked";

const FIRST = 6; // categories shown before "Show all"

const shareText = (share: number) => (share > 0 && share < 1 ? "under 1%" : Math.round(share) + "%");

// Where the money went: one bar per category, as long as its part of the biggest one
export function SpendingCard({ summary, unit, period, notBought }: {
  summary: SpendingSummary;
  unit: string;
  period: Period;
  notBought: string; // priced checklist items of the period that are not ticked, added up; "0" for none
}) {
  const [all, setAll] = useState(false);
  const spent = summary.rows.filter((row) => row.current !== "0");
  const stopped = summary.rows.filter((row) => row.current === "0" && row.previous !== "0");
  const shown = all ? spent : spent.slice(0, FIRST);
  const largest = Number(spent[0]?.current ?? 0);

  return (
    <div className="insights-part">
      {spent.length === 0 ? (
        <p className="insights-quiet">Nothing spent {period.whole ? "that month" : "yet this month"}.</p>
      ) : (
        <ul className="insights-categories" aria-label="Spending by category">
          {shown.map((row) => (
            <li key={row.category}>
              <strong>{capital(row.category)}</strong>
              <span className="insights-amount">
                <b>{money(row.current, unit)}</b> {shareText(row.share)}
              </span>
              <span className="insights-bar" aria-hidden="true">
                <i style={{ width: (largest ? (100 * Number(row.current)) / largest : 0) + "%" }} />
              </span>
              {summary.before !== "0" && (
                <small>{row.previous === "0" ? `nothing ${period.against}` : changeText(row.delta, unit, period.against)}</small>
              )}
            </li>
          ))}
        </ul>
      )}

      {spent.length > FIRST && (
        <button type="button" className="insights-more" aria-expanded={all} onClick={() => setAll(!all)}>
          {all ? "Show fewer" : `Show all ${spent.length} categories`}
        </button>
      )}

      {stopped.length > 0 && (
        <p className="insights-quiet">
          Nothing this time on {stopped.slice(0, FIRST).map((row) => `${row.category} (${money(row.previous, unit)} ${period.against})`).join(", ")}
          {stopped.length > FIRST ? ` and ${stopped.length - FIRST} more` : ""}.
        </p>
      )}
      {notBought !== "0" && <p className="insights-quiet">Not counted: {money(notBought, unit)} on your checklists that is not ticked yet.</p>}

      <HowWorked>
        Everything in your spending lists {period.whole ? "that month" : "from the 1st up to today"}, added up by category. The
        comparison covers {period.whole ? "the whole month before" : "the same days of last month"}. Checklist items count once you tick
        them. Different currencies are never added together.
      </HowWorked>
    </div>
  );
}
