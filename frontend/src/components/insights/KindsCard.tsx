import type { Load, RecordsWindow } from "../../pages/useInsightsData";
import { kindsSummary } from "../../services/insightsKinds";
import type { Month } from "../../services/journalStats";
import type { TrackerList } from "../../types";

// The habit, measure (water, sleep) and reading lists for the chosen month, as plain sentences.
export function KindsCard({ lists, records, month }: { lists: Load<TrackerList[]>; records: Load<RecordsWindow>; month: Month }) {
  if (lists.status === "error" || records.status === "error") {
    return <p className="error-message" role="alert">Habits and measures could not be loaded.</p>;
  }

  if (lists.status === "loading" || records.status === "loading") return <p className="list-note">Loading…</p>;

  const rows = kindsSummary(lists.data, records.data.items, month);

  if (rows.length === 0) return <p className="list-note">No habit, measure or reading lists yet. Add one on the Tracker page.</p>;

  return (
    <div className="insights-kinds">
      {rows.map((row) => (
        <div key={row.listId} className="insights-kind">
          <h3>{row.name}</h3>
          <ul>{row.lines.map((line) => <li key={line}>{line}</li>)}</ul>
        </div>
      ))}
    </div>
  );
}
