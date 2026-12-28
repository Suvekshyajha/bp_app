import { shortDay, type Period } from "../../services/insightsPeriod";
import type { WeekLine } from "../../services/insightsWeek";

// The last week that is over against the one before it. Added up like the rest of the page, with no text by the AI.
export function WeekCard({ week, lines }: { week: Period; lines: WeekLine[] }) {
  return (
    <section className="insights-card insights-week" aria-labelledby="insights-week">
      <h2 id="insights-week">Your last week</h2>
      <p className="insights-quiet">{shortDay(week.from)} to {shortDay(week.to)}, Monday to Sunday.</p>
      {lines.length === 0 ? (
        <p className="insights-quiet">Nothing saved in the last two weeks. What you save this week is reviewed here on Monday.</p>
      ) : (
        <dl>
          {lines.map((line) => (
            <div key={line.id}>
              <dt>{line.label}</dt>
              <dd><strong>{line.value}</strong>{line.notes.map((note) => <small key={note}>{note}</small>)}</dd>
            </div>
          ))}
        </dl>
      )}
    </section>
  );
}
