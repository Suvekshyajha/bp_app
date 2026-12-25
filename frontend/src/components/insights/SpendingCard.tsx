import type { Period } from "../../services/insightsPeriod";
import type { SpendingSummary } from "../../services/insightsSpending";
import { capital, changeText, money } from "../../services/insightsSummary";
import type { ExpenseRecord } from "../../types";
import { BarList } from "./BarList";

const shareText = (share: number) => (share > 0 && share < 1 ? "under 1%" : Math.round(share) + "%");

// Where the money went, by category. `entries` are the period's entries in this unit, the newest first.
export function SpendingCard({ summary, unit, entries, period }: { summary: SpendingSummary; unit: string; entries: ExpenseRecord[]; period: Period }) {
  const rows = summary.rows.filter((row) => row.current !== "0").map((row) => ({
    title: row.category, value: money(row.current, unit), note: shareText(row.share), size: Number(row.current),
    change: row.previous === "0" ? undefined : capital(changeText(row.delta, unit, period.against)),
    entries: entries.filter((entry) => entry.category === row.category),
  }));

  return <BarList rows={rows} label="Spending by category" what="categories" tone="money" describe={(entry) => money(entry.amount, entry.unit)} />;
}
