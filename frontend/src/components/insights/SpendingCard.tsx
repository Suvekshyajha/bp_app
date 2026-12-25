import type { Period } from "../../services/insightsPeriod";
import { addAmounts } from "../../services/expenseMonths";
import { entriesOf, spendingSummary } from "../../services/insightsSpending";
import { capital, changeText, money, plural } from "../../services/insightsSummary";
import type { ExpenseRecord } from "../../types";
import type { Load } from "../../hooks/useLoad";
import { UnitSwitch } from "../UnitSwitch";
import { BarList } from "./BarList";
import { SpendingPie, type Slice } from "./SpendingPie";

export type GroupBy = "type" | "item" | "list";

const SLICES = 6; // colours that stay apart for everyone; the smaller groups are one grey slice
const colorOf = (index: number) => (index < SLICES ? `var(--slice-${index + 1})` : "var(--slice-rest)");

const shareText = (share: number) => (share > 0 && share < 1 ? "under 1%" : Math.round(share) + "%");

// Where the money went: a circle for how the total is divided, then a sum for each group and the total at the bottom. The model only says which
// type an item is; every amount here is added up from the records.
export function SpendingCard({ records, unit, period, types, listNames, chosen, onChoose }: {
  records: ExpenseRecord[]; // money that was spent, of any day and unit
  unit: string;
  period: Period;
  types: Load<Record<string, string>>; // item in lower case -> type; without it there is no grouping by type
  listNames: ReadonlyMap<string, string>; // the lists with spending in them
  chosen: GroupBy | null;
  onChoose: (by: GroupBy) => void;
}) {
  const options: GroupBy[] = [...(listNames.size > 1 ? ["list" as const] : []), ...(types.status === "error" ? [] : ["type" as const]), "item"];
  const by = chosen && options.includes(chosen) ? chosen : options[0];
  const typeOf = types.status === "ready" ? types.data : {};
  const groupOf = (record: ExpenseRecord) => {
    if (by === "item") return record.category;
    if (by === "list") return listNames.get(record.listId ?? "") ?? "Other";

    const item = record.category.trim().toLowerCase();

    return Object.hasOwn(typeOf, item) ? typeOf[item] : "Other";
  };
  const summary = spendingSummary(records, period, unit, groupOf);
  const entries = entriesOf(records, unit, period);
  const groups = summary.rows.filter((row) => row.current !== "0");
  const rows = groups.map((row, index) => ({
    color: groups.length > 1 ? colorOf(index) : undefined, title: row.category, value: money(row.current, unit), note: shareText(row.share), size: Number(row.current),
    change: row.previous === "0" ? undefined : capital(changeText(row.delta, unit, period.against)),
    entries: entries.filter((entry) => groupOf(entry) === row.category),
  }));
  const rest = groups.slice(SLICES);
  const slices: Slice[] = groups.slice(0, SLICES).map((row, index) => ({ title: row.category, value: money(row.current, unit), share: row.share, color: colorOf(index) }));
  if (rest.length > 0) {
    slices.push({
      title: `${rest.length} smaller`, value: money(addAmounts(rest.map((row) => row.current)), unit),
      share: rest.reduce((sum, row) => sum + row.share, 0), color: colorOf(SLICES),
    });
  }
  const from = new Set(entries.map((entry) => entry.listId)).size;

  return (
    <div className="insights-part">
      {options.length > 1 && (
        <div className="insights-currency">
          <span aria-hidden="true">Group by</span>
          <UnitSwitch units={options} value={by} onChange={(value) => onChoose(value as GroupBy)} label="Group by" nameOf={capital} />
        </div>
      )}
      {by === "type" && types.status === "loading"
        ? <p className="insights-quiet" role="status">Sorting your spending into types…</p>
        : <>
            {slices.length > 1 && <SpendingPie key={"pie" + by} slices={slices} total={money(summary.total, unit)} label={"Spending by " + by} />}
            <BarList key={by} rows={rows} label={"Spending by " + by} what={by + "s"} tone="money" named={by !== "item"} describe={(entry) => money(entry.amount, entry.unit)} />
          </>}
      <p className="insights-total">
        <strong>Total</strong>
        <span>{plural(entries.length, "entry", "entries")}{from > 1 && ` from ${from} lists`}</span>
        <b>{money(summary.total, unit)}</b>
      </p>
      {by === "type" && types.status === "ready" && (
        <p className="insights-quiet">AI sorts the item names into types. The amounts are added up from your entries.</p>
      )}
    </div>
  );
}
