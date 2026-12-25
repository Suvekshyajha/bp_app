import { useState } from "react";
import type { Load } from "../../hooks/useLoad";
import { unitName } from "../../services/currencies";
import type { Period } from "../../services/insightsPeriod";
import { entriesOf, purchasesOf, runningTotal, spentBetween, type NoPrice, type Spending, type SpendingSummary } from "../../services/insightsSpending";
import { money, spentHeadline } from "../../services/insightsSummary";
import type { Month } from "../../services/journalStats";
import { monthBounds, shiftMonth } from "../../services/journalStats";
import { monthName } from "../../services/monthLabel";
import type { BudgetCardData } from "../../types";
import { UnitSwitch } from "../UnitSwitch";
import { BudgetsCard } from "./BudgetsCard";
import { NoPriceList, PurchaseList } from "./PurchaseList";
import { SpendingCard, type GroupBy } from "./SpendingCard";
import { SpendingLine } from "./SpendingLine";

export const MIN_SPENT_DAYS = 5; // days with spending before a chart or an average a day says anything

// What was spent, in one currency at a time: a sentence and one picture, then the purchases themselves and the budgets
export function MoneySection({ spending, summary, units, unit, onUnit, period, month, noPrice, types, listNames, trackerHref, budgets, budgetsNow }: {
  spending: Spending | null;
  summary: SpendingSummary | null; // null: no money saved in this month or the one before
  units: string[];
  unit: string;
  onUnit: (unit: string) => void;
  period: Period;
  month: Month;
  noPrice: NoPrice[]; // bought in the period, but no money was saved for it
  types: Load<Record<string, string>>;
  listNames: ReadonlyMap<string, string>; // the lists with spending in them
  trackerHref: string; // where a price can be added
  budgets: BudgetCardData[];
  budgetsNow: boolean; // the month shown is the running one
}) {
  const [groupBy, setGroupBy] = useState<GroupBy | null>(null);
  const entries = spending ? entriesOf(spending.counted, unit, period) : [];
  const purchases = spending ? purchasesOf(spending, period) : [];
  const enough = new Set(entries.map((entry) => entry.entryDate)).size >= MIN_SPENT_DAYS;
  const waiting = spending ? spentBetween(spending.waiting, unit, period.from, period.to) : "0";
  const hasLeft = entries.length > 0 || waiting !== "0" || budgets.length > 0;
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

      <div className="insights-money">
        {hasLeft && (
          <div className="insights-part">
          {spending && entries.length > 0 && (
              <SpendingCard
                key={unit + period.from} records={spending.counted} unit={unit} period={period} types={types} listNames={listNames}
                chosen={groupBy} onChoose={setGroupBy}
              />
            )}

          {waiting !== "0" && <p className="insights-quiet">Not counted: {money(waiting, unit)} on your checklists that is not ticked yet.</p>}
          {budgets.length > 0 && (
            <div>
              <h3>{budgetsNow ? "Budgets" : "Budgets, as they are now"}</h3>
              <BudgetsCard budgets={budgets} />
            </div>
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
          </div>
        )}
        {(purchases.length > 0 || noPrice.length > 0) && (
          <div className="insights-part">
          {purchases.length > 0 && <PurchaseList key={"bought" + period.from} purchases={purchases} listNames={listNames} />}
          {noPrice.length > 0 && <NoPriceList key={"noprice" + period.from} items={noPrice} href={trackerHref} />}
          </div>
        )}
      </div>
    </div>
  );
}
