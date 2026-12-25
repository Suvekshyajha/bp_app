import type { ReactNode } from "react";
import { DumbbellIcon, PencilIcon, SmileIcon, WalletIcon } from "../Icons";

export interface SummaryTile {
  id: "money" | "habits" | "journal" | "mood"; // the heading it jumps to: "insights-" + id
  label: string;
  value: string;
  notes: string[];
}

const LOOK: Record<SummaryTile["id"], { tone: string; icon: ReactNode }> = {
  money: { tone: "is-money", icon: <WalletIcon /> },
  habits: { tone: "is-trained", icon: <DumbbellIcon /> },
  journal: { tone: "is-wrote", icon: <PencilIcon /> },
  mood: { tone: "is-mood", icon: <SmileIcon /> },
};

// Moves the reader, and the keyboard, to a part of the page
function jumpTo(id: string) {
  const heading = document.getElementById("insights-" + id);

  heading?.focus({ preventScroll: true });
  heading?.scrollIntoView?.({ block: "start" });
}

// The month in four numbers. Each one leads to the part that explains it.
export function SummaryTiles({ tiles }: { tiles: SummaryTile[] }) {
  return (
    <ul className="insights-summary" aria-label="Your month at a glance">
      {tiles.map((tile) => (
        <li key={tile.id}>
          <button type="button" className={LOOK[tile.id].tone} onClick={() => jumpTo(tile.id)}>
            <span className="insights-summary-label">{LOOK[tile.id].icon} {tile.label}</span>
            <strong>{tile.value}</strong>
            {tile.notes.map((note) => <small key={note}>{note}</small>)}
          </button>
        </li>
      ))}
    </ul>
  );
}
