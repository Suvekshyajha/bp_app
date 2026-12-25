import { Link } from "react-router-dom";
import { unitName } from "../../services/currencies";
import type { Period } from "../../services/insightsPeriod";
import { entriesOf, runningTotal, spentBetween, type Spending, type SpendingSummary } from "../../services/insightsSpending";
import { money, plural, spendingNotes, spentHeadline } from "../../services/insightsSummary";
import type { Month } from "../../services/journalStats";
import { monthBounds, shiftMonth } from "../../services/journalStats";
import { monthName } from "../../services/monthLabel";
import type { BudgetCardData } from "../../types";
import { UnitSwitch } from "../UnitSwitch";
import { BudgetsCard } from "./BudgetsCard";
import { EntryList, SpendingCard } from "./SpendingCard";
import { SpendingLine } from "./SpendingLine";

export const MIN_SPENT_DAYS = 5; // days with spending before a line or an average a day says anything

// What was spent, in one currency at a time: a sentence, one picture, and the budgets
export function MoneySection({ spending, summary, units, unit, onUnit, period, month, unnamed, budgets, budgetsNow }: {
  spending: Spending | null;
  summary: SpendingSummary | null; // null: no money saved in this month or the one before
  units: string[];
  unit: string;
  onUnit: (unit: string) => void;
  period: Period;
  month: Month;
  unnamed: number; // entries of the period with no currency
  budgets: BudgetCardData[];
  budgetsNow: boolean; // the month shown is the running one
}) {
  const entries = spending ? entriesOf(spending.counted, unit, period) : [];
  const enough = new Set(entries.map((entry) => entry.entryDate)).size >= MIN_SPENT_DAYS;
  const waiting = spending ? spentBetween(spending.waiting, unit, period.from, period.to) : "0";
  const before = shiftMonth(month, -1);
  const beforeBounds = monthBounds(before);

  return (
    <div className="insights-part">
      {summary && <p className="insights-headline">{spentHeadline(summary, unit, period, monthName(month))}</p>}
      {units.length > 1 && (
        <div className="insights-currency">
          <span aria-hidden="true">Currency</span>
          <UnitSwitch units={units} value={unit} onChange={onUnit} label="Currency" nameOf={unitName} />
        </div>
      )}

      {summary && enough && spendingNotes(summary, unit, period).map((line) => <p key={line} className="insights-line">{line}</p>)}
      {summary && entries.length > 0 && !enough && <EntryList key={unit + period.from} entries={entries} />}
      {summary && enough && summary.rows.filter((row) => row.current !== "0").length > 1 && (
        <SpendingCard key={unit + period.from} summary={summary} unit={unit} />
      )}

      {waiting !== "0" && <p className="insights-quiet">Not counted: {money(waiting, unit)} on your checklists that is not ticked yet.</p>}
      {unnamed > 0 && (
        <p className="insights-quiet">
          {plural(unnamed, "entry has", "entries have")} no currency, so {unnamed === 1 ? "it is" : "they are"} not counted.{" "}
          <Link to="/expenses">Add one in the Tracker</Link>
        </p>
      )}

      {summary && spending && enough && (
        <details className="insights-how">
          <summary>Day by day</summary>
          <SpendingLine
            now={runningTotal(spending.counted, unit, period.from, period.to)}
            before={runningTotal(spending.counted, unit, beforeBounds.from, beforeBounds.to)}
            unit={unit} nowName={monthName(month)} beforeName={monthName(before)} perDay={summary.perDay}
          />
        </details>
      )}

      {budgets.length > 0 && (
        <div>
          <h3>{budgetsNow ? "Budgets" : "Budgets, as they are now"}</h3>
          <BudgetsCard budgets={budgets} />
        </div>
      )}
    </div>
  );
}
