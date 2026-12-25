export interface SummaryTile {
  id: "money" | "habits" | "journal" | "mood"; // the heading it jumps to: "insights-" + id
  label: string;
  mark: "spent" | "trained" | "wrote" | null;
  value: string;
  notes: string[];
}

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
          <button type="button" className={"is-" + (tile.mark ?? "mood")} onClick={() => jumpTo(tile.id)}>
            <span className="insights-summary-label">{tile.mark && <i className={"mark mark-" + tile.mark} aria-hidden="true" />} {tile.label}</span>
            <strong>{tile.value}</strong>
            {tile.notes.map((note) => <small key={note}>{note}</small>)}
          </button>
        </li>
      ))}
    </ul>
  );
}
