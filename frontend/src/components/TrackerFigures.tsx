import { StatCard } from "./StatCard";
import type { ExpenseRecord, ExpenseTotal, TrackerList } from "../types";
import { addAmounts } from "../services/expenseMonths";
import { formatAmount } from "../services/expenseText";
import { personalBests, trainingDays } from "../services/workoutStats";

// The line of figures over a money, shopping or workout list. `failed` says that a missing number will not come.
export function TrackerFigures({ kind, checklist, list, totals, training, rangeLabel, failed }: {
  kind: TrackerList["kind"] | null;
  checklist: boolean;
  list: { items: ExpenseRecord[]; matched: number } | null;
  totals: ExpenseTotal[] | null;
  training: ExpenseRecord[] | null;
  rangeLabel: string;
  failed: boolean;
}) {
  const workout = kind === "workout";
  const headline = (totals ?? []).reduce<Map<string, string[]>>((sums, line) => {
    sums.set(line.unit, [...(sums.get(line.unit) ?? []), line.total]);
    return sums;
  }, new Map());

  // Highest single amount, within the unit used most: currencies are not compared
  const shownItems = list?.items ?? [];
  const unitUse = new Map<string, number>();
  for (const item of shownItems) unitUse.set(item.unit, (unitUse.get(item.unit) ?? 0) + 1);
  const mainUnit = [...unitUse.keys()].sort((a, b) => unitUse.get(b)! - unitUse.get(a)!)[0] ?? "";
  const highest = shownItems.filter((item) => item.unit === mainUnit)
    .reduce<ExpenseRecord | null>((best, item) => (!best || Number(item.amount) > Number(best.amount) ? item : best), null);
  const capped = !!list && list.matched > list.items.length;
  const categoryCount = totals ? new Set(totals.map((line) => line.category)).size : null;
  const bought = shownItems.filter((item) => item.done).length;
  const waiting = failed ? "–" : "…";

  return (
      <div className="tracker-stats">
        <StatCard title={workout ? "Workouts" : checklist ? "Total price" : "Total spending"}
          label={workout ? "Workouts logged" : "Total of this list"}
          hint={rangeLabel}>
          {workout ? (
            <strong>{list ? list.matched : waiting}</strong>
          ) : totals === null ? (
            <p className="journal-empty">{failed ? "Not loaded." : "Loading…"}</p>
          ) : headline.size === 0 ? (
            <p className="journal-empty">Nothing recorded in this range.</p>
          ) : (
            <p className="expense-headline-numbers">
              {[...headline.keys()].sort().map((unit) => (
                <strong key={unit}>{formatAmount(addAmounts(headline.get(unit)!)) + (unit ? " " + unit : "")}</strong>
              ))}
            </p>
          )}
        </StatCard>
        {workout ? (
          <>
            <StatCard title="Training days" hint="last 12 months">
              <strong>{training ? trainingDays(training).size : waiting}</strong>
            </StatCard>
            <StatCard title="Exercises" hint={rangeLabel}>
              <strong>{categoryCount ?? waiting}</strong>
            </StatCard>
            <StatCard title="Bests on record" hint="last 12 months">
              <strong>{training ? personalBests(training).length : waiting}</strong>
            </StatCard>
          </>
        ) : (
          <>
            <StatCard title={checklist ? "Items" : "Total records"} hint={rangeLabel}>
              <strong>{list ? list.matched : waiting}</strong>
            </StatCard>
            {checklist ? (
              <>
                <StatCard title="Ticked off" hint={capped ? "of the newest " + shownItems.length : "bought so far"}>
                  <strong>{list ? bought : waiting}</strong>
                </StatCard>
                <StatCard title="Still to buy" hint={capped ? "of the newest " + shownItems.length : "left on the list"}>
                  <strong>{list ? shownItems.length - bought : waiting}</strong>
                </StatCard>
              </>
            ) : (
              <>
                <StatCard title="Highest expense"
                  hint={highest ? highest.category + (capped ? " (newest " + shownItems.length + ")" : "") + (unitUse.size > 1 ? " · " + (mainUnit || "no unit") + " only" : "") : rangeLabel}>
                  <strong>{highest ? formatAmount(highest.amount) + (highest.unit ? " " + highest.unit : "") : list ? "–" : waiting}</strong>
                </StatCard>
                <StatCard title="Categories" hint={rangeLabel}>
                  <strong>{categoryCount ?? waiting}</strong>
                </StatCard>
              </>
            )}
          </>
        )}
      </div>
  );
}
