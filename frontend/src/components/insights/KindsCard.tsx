import { useState } from "react";
import type { KindTile, KindsList } from "../../services/insightsKinds";
import { capital } from "../../services/insightsSummary";

const FIRST = 8; // tiles of one list shown before "Show all"

function Tiles({ tiles }: { tiles: KindTile[] }) {
  const [all, setAll] = useState(false);

  return (
    <>
      <ul className="insights-tiles">
        {(all ? tiles : tiles.slice(0, FIRST)).map((tile) => (
          <li key={tile.title + tile.value}>
            <span>{capital(tile.title)}</span>
            <strong>{tile.value}</strong>
            <small>{tile.note}</small>
          </li>
        ))}
      </ul>
      {tiles.length > FIRST && (
        <button type="button" className="insights-more" aria-expanded={all} onClick={() => setAll(!all)}>
          {all ? "Show fewer" : `Show all ${tiles.length}`}
        </button>
      )}
    </>
  );
}

// The habit, measure (water, sleep) and reading lists, and quantities from spending lists, as a few numbers each.
// Lists with nothing in the month share one line.
export function KindsCard({ lists }: { lists: KindsList[] }) {
  const empty = lists.filter((list) => list.tiles.length === 0).map((list) => list.name);

  return (
    <div className="insights-kinds">
      {lists.filter((list) => list.tiles.length > 0).map((list) => (
        <div key={list.listId} role="group" aria-label={list.name}>
          <h4>{list.name}</h4>
          <Tiles tiles={list.tiles} />
        </div>
      ))}
      {empty.length > 0 && <p className="insights-quiet">Nothing logged in {empty.join(", ")}.</p>}
    </div>
  );
}
