import type { Tile } from "../../services/insightsSummary";

export function SummaryTiles({ tiles }: { tiles: Tile[] }) {
  return (
    <ul className="insights-tiles" aria-label="This month in short">
      {tiles.map((tile) => (
        <li key={tile.id}>
          <span>{tile.label}</span>
          <strong>{tile.value}</strong>
          <small>{tile.note}</small>
        </li>
      ))}
    </ul>
  );
}
