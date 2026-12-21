import { useState } from "react";
import { ArrowRightIcon } from "../components/Icons";
import { WorkspaceShell } from "../components/WorkspaceShell";
import { monthOf, shiftMonth, type Month } from "../services/journalStats";
import { localDate } from "../services/journalText";

const sameMonth = (a: Month, b: Month) => a.year === b.year && a.month === b.month;

const monthName = (shown: Month) =>
  new Date(shown.year, shown.month, 1).toLocaleDateString(undefined, { month: "long", year: "numeric" });

const CARDS = [
  { id: "spending", title: "Spending" },
  { id: "budgets", title: "Budgets" },
  { id: "activity", title: "Training and journaling" },
  { id: "mood", title: "Mood and habits" },
] as const;

// Worked out from what is already saved, never by the AI and never stored: one place to see spending,
// budgets, training, writing and mood side by side.
export function InsightsPage({ onLogout, displayName = "" }: { onLogout: () => void; displayName?: string }) {
  const thisMonth = monthOf(localDate(new Date()));
  const [month, setMonth] = useState<Month>(thisMonth);
  const atNow = sameMonth(month, thisMonth);

  return (
    <WorkspaceShell current="insights" title="Insights" displayName={displayName} onLogout={onLogout}>
      <main className="library-page journal-page insights-page">
        <div className="journal-inner">
          <header className="journal-head">
            <div>
              <span className="journal-kicker">YOUR DATA, TOGETHER</span>
              <h1>Insights</h1>
              <p>Added up from what you have saved. Nothing here is written by the AI or stored anywhere else.</p>
            </div>

            <div className="insights-picker" role="group" aria-label="Month">
              <button type="button" aria-label="Previous month" onClick={() => setMonth(shiftMonth(month, -1))}>
                <span className="insights-flip"><ArrowRightIcon /></span>
              </button>
              <strong data-testid="insights-month" aria-live="polite">{monthName(month)}</strong>
              <button type="button" aria-label="Next month" disabled={atNow} onClick={() => setMonth(shiftMonth(month, 1))}>
                <ArrowRightIcon />
              </button>
              {!atNow && (
                <button type="button" className="insights-now" onClick={() => setMonth(thisMonth)}>This month</button>
              )}
            </div>
          </header>

          <div className="insights-grid">
            {CARDS.map((card) => (
              <section key={card.id} className="journal-card insights-card" aria-labelledby={`insights-${card.id}`}>
                <div className="journal-card-head"><h2 id={`insights-${card.id}`}>{card.title}</h2></div>
                <div data-card={card.id} />
              </section>
            ))}
          </div>
        </div>
      </main>
    </WorkspaceShell>
  );
}
