import type { KindsList } from "../../services/insightsKinds";
import { capital } from "../../services/insightsSummary";

// The habit, measure (water, sleep) and reading lists, as a few numbers each
export function KindsCard({ lists }: { lists: KindsList[] }) {
  return (
    <div className="insights-kinds">
      {lists.map((list) => (
        <section key={list.listId} aria-label={list.name}>
          <h3>{list.name}</h3>
          {list.tiles.length === 0 ? (
            <p className="insights-quiet">Nothing logged this month.</p>
          ) : (
            <ul className="insights-tiles is-small">
              {list.tiles.map((tile) => (
                <li key={tile.title + tile.value}>
                  <span>{capital(tile.title)}</span>
                  <strong>{tile.value}</strong>
                  <small>{tile.note}</small>
                </li>
              ))}
            </ul>
          )}
        </section>
      ))}
    </div>
  );
}
