import { useState, type ReactNode } from "react";
import type { KindsList } from "../../services/insightsKinds";
import { capital } from "../../services/insightsSummary";
import { BookIcon, BoxIcon, CheckIcon, DropIcon, MoonIcon, PulseIcon } from "../Icons";

const FIRST = 8; // tiles shown before "Show all"

// "In total, logged on 1 day", "On average a day, over 3 days logged", "Finished: Dune"
const JOIN: Partial<Record<KindsList["kind"], string>> = { average: " ", reading: ": " };

// Decoration only: the words beside it say what the number is
function iconOf(list: KindsList): ReactNode {
  if (list.kind === "habit") return <CheckIcon />;
  if (list.kind === "reading") return <BookIcon />;
  if (list.kind === "spending") return <BoxIcon />;
  if (/water|drink/i.test(list.name)) return <DropIcon />;

  return /sleep/i.test(list.name) ? <MoonIcon /> : <PulseIcon />;
}

// The habit, measure (water, sleep) and reading lists, and quantities from spending lists, one small tile for each
// number. A habit or a thing goes by its own name, the others by their list's. Lists with nothing share one line.
export function KindsCard({ lists }: { lists: KindsList[] }) {
  const [all, setAll] = useState(false);
  const empty = lists.filter((list) => list.tiles.length === 0).map((list) => list.name);
  const tiles = lists.flatMap((list) => list.tiles.map((tile) => {
    const named = list.kind === "habit" || list.kind === "spending";

    return {
      key: list.listId + tile.title + tile.value, icon: iconOf(list), value: tile.value,
      label: named ? capital(tile.title) : list.name, note: named ? tile.note : tile.title + (JOIN[list.kind] ?? ", ") + tile.note,
    };
  }));

  return (
    <div className="insights-part">
      {tiles.length > 0 && (
        <ul className="insights-tiles" aria-label="Things you track">
          {(all ? tiles : tiles.slice(0, FIRST)).map((tile) => (
            <li key={tile.key}>
              <span>{tile.icon} {tile.label}</span>
              <strong>{tile.value}</strong>
              <small>{capital(tile.note)}</small>
            </li>
          ))}
        </ul>
      )}
      {tiles.length > FIRST && (
        <button type="button" className="insights-more" aria-expanded={all} onClick={() => setAll(!all)}>
          {all ? "Show fewer" : `Show all ${tiles.length}`}
        </button>
      )}
      {empty.length > 0 && <p className="insights-quiet">Nothing logged in {empty.join(", ")}.</p>}
    </div>
  );
}
