import { useState, type CSSProperties } from "react";
import { capital } from "../../services/insightsSummary";

export interface Slice {
  title: string;
  value: string; // the amount, as it is read
  share: number; // percent of the whole, 0 to 100
  color: string;
}

const RADIUS = 78;
const GAP = 0.5; // percent of the circle left open between two slices

// How the total is divided. The rows under it hold the same numbers and colours, so nothing depends on seeing the
// circle; pointing at a slice shows it in the middle.
export function SpendingPie({ slices, total, label }: { slices: Slice[]; total: string; label: string }) {
  const [at, setAt] = useState<number | null>(null);
  const shown = at === null ? undefined : slices[at];
  const starts = slices.map((_, index) => slices.slice(0, index).reduce((sum, slice) => sum + slice.share, 0));

  return (
    <div className="insights-pie">
      <svg viewBox="0 0 200 200" role="img" aria-label={`${label}: ${slices.map((slice) => `${capital(slice.title)} ${Math.round(slice.share)}%`).join(", ")}`}>
        <circle className="insights-pie-edge" cx="100" cy="100" r={RADIUS} />
        {slices.map((slice, index) => (
          <circle
            key={slice.title} cx="100" cy="100" r={RADIUS} pathLength={100} transform="rotate(-90 100 100)"
            strokeDasharray={`${Math.max(slice.share - GAP, 0.3)} 100`} strokeDashoffset={-starts[index]}
            className={at !== null && at !== index ? "is-dim" : undefined} style={{ stroke: slice.color } as CSSProperties}
            onPointerEnter={() => setAt(index)} onPointerLeave={() => setAt(null)}
          />
        ))}
      </svg>
      <p aria-hidden="true">
        <span>{shown ? capital(shown.title) : "Total"}</span>
        <strong>{(shown ? shown.value : total).replace(/ /g, "\u00a0")}</strong>
        {shown && <span>{Math.round(shown.share)}%</span>}
      </p>
    </div>
  );
}
