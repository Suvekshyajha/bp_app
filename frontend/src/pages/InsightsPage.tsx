import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { ArrowRightIcon } from "../components/Icons";
import { ActivityCard } from "../components/insights/ActivityCard";
import { BudgetsCard } from "../components/insights/BudgetsCard";
import { KindsCard } from "../components/insights/KindsCard";
import { MoodCard } from "../components/insights/MoodCard";
import { SpendingCard } from "../components/insights/SpendingCard";
import { SpendingLine } from "../components/insights/SpendingLine";
import { SummaryTiles } from "../components/insights/SummaryTiles";
import { UnitSwitch } from "../components/UnitSwitch";
import { WorkspaceShell } from "../components/WorkspaceShell";
import { kindsSummary } from "../services/insightsKinds";
import { moodBetween } from "../services/insightsMood";
import { periodOf, within } from "../services/insightsPeriod";
import { runningTotal, spendingOf, spendingSummary, spendingUnits, spentBetween } from "../services/insightsSpending";
import { budgetTile, daysTile, highlights, moodTile, spentTile, type Counted, type Tile } from "../services/insightsSummary";
import { monthBounds, monthOf, shiftMonth, type Month } from "../services/journalStats";
import { localDate } from "../services/journalText";
import { monthName } from "../services/monthLabel";
import { useInsightsData, type Load } from "./useInsightsData";

const sameMonth = (a: Month, b: Month) => a.year === b.year && a.month === b.month;
const ready = <T,>(load: Load<T>): T | null => (load.status === "ready" ? load.data : null);

function Section({ id, title, order, children }: { id: string; title: string; order: number; children: ReactNode }) {
  return (
    <section className="insights-card" style={{ order }} aria-labelledby={"insights-" + id}>
      <h2 id={"insights-" + id}>{title}</h2>
      {children}
    </section>
  );
}

// Worked out in the browser from what is already saved, never by the AI and never stored. A part that the user has
// no list, budget or journal for is left out, and one that could not be read is named at the top.
export function InsightsPage({ onLogout, displayName = "" }: { onLogout: () => void; displayName?: string }) {
  const today = localDate(new Date());
  const thisMonth = monthOf(today);
  const [month, setMonth] = useState<Month>(thisMonth);
  const [chosenUnit, setUnit] = useState<string | null>(null);
  const atNow = sameMonth(month, thisMonth);
  const data = useInsightsData(month, onLogout);
  const period = periodOf(month, today);

  const lists = ready(data.lists);
  const records = ready(data.records);
  const days = ready(data.days);
  const budgets = ready(data.budgets) ?? [];

  const loading = [data.lists, data.records, data.days, data.budgets].some((load) => load.status === "loading");
  const failed = [
    (data.lists.status === "error" || data.records.status === "error") && "your lists",
    data.days.status === "error" && "your journal",
    data.lists.status !== "error" && data.budgets.status === "error" && "your budgets",
  ].filter(Boolean);

  // Money
  const spending = lists && records ? spendingOf(records.items, lists) : null;
  const units = spending ? spendingUnits(spending.counted, period) : [];
  const unit = chosenUnit !== null && units.includes(chosenUnit) ? chosenUnit : (units[0] ?? "");
  const summary = spending && units.length > 0 ? spendingSummary(spending.counted, period, unit) : null;

  // Training, writing and mood
  const workouts = lists?.filter((entry) => entry.kind === "workout").map((entry) => entry.id) ?? [];
  const workoutIds = records && workouts.length > 0 ? new Set(workouts) : null;
  const trainingDays = workoutIds && records
    ? new Set(records.items.filter((record) => record.listId !== undefined && workoutIds.has(record.listId)).map((record) => record.entryDate))
    : null;
  const count = (found: string[]): Counted => ({
    now: found.filter((day) => within(day, period.from, period.to)).length,
    before: found.filter((day) => within(day, period.beforeFrom, period.beforeTo)).length,
  });
  const trained = trainingDays && trainingDays.size > 0 ? count([...trainingDays]) : null;
  const written = days?.filter((day) => day.count > 0).map((day) => day.date) ?? [];
  const wrote = written.length > 0 ? count(written) : null;
  const hasMood = Boolean(days?.some((day) => day.mood));
  const kinds = lists && records ? kindsSummary(lists, records.items, period) : [];

  const tiles = [
    summary && spentTile(summary, unit, period),
    atNow && budgetTile(budgets), // a budget is as it stands now, so it says nothing about an older month
    trained && daysTile("trained", trained, period),
    wrote && daysTile("wrote", wrote, period),
    days && moodTile(moodBetween(days, period.from, period.to), moodBetween(days, period.beforeFrom, period.beforeTo), period),
  ].filter((tile): tile is Tile => Boolean(tile));
  const notable = highlights({ summary, unit, period, budgets: atNow ? budgets : [], trained });
  const nothing = !loading && failed.length === 0 && tiles.length === 0 && kinds.length === 0 && budgets.length === 0;
  const before = shiftMonth(month, -1);
  const beforeBounds = monthBounds(before);

  // Dealt out left and right, so a short section never leaves a hole beside a tall one. `order` puts them back in
  // this order when there is room for one column only.
  const sections = [
    summary && spending && {
      id: "spending", title: "Where your money went",
      body: (
        <SpendingCard
          key={unit + period.from} summary={summary} unit={unit} period={period}
          notBought={spentBetween(spending.waiting, unit, period.from, period.to)}
        />
      ),
    },
    summary && spending && summary.total !== "0" && {
      id: "line", title: "Spending through the month",
      body: (
        <SpendingLine
          now={runningTotal(spending.counted, unit, period.from, period.to)}
          before={runningTotal(spending.counted, unit, beforeBounds.from, beforeBounds.to)}
          unit={unit} nowName={monthName(month)} beforeName={monthName(before)} perDay={summary.perDay}
        />
      ),
    },
    budgets.length > 0 && { id: "budgets", title: atNow ? "Budgets" : "Budgets, as they are now", body: <BudgetsCard budgets={budgets} /> },
    hasMood && days && { id: "mood", title: "Mood, week by week", body: <MoodCard days={days} trainingDays={trainingDays} /> },
    (trained || wrote) && {
      id: "activity", title: trained && wrote ? "Days you trained and wrote" : trained ? "Days you trained" : "Days you wrote",
      body: <ActivityCard records={records?.items ?? []} workoutIds={trained ? workoutIds : null} days={wrote ? days : null} month={month} today={today} />,
    },
    kinds.length > 0 && { id: "kinds", title: "Habits and measures", body: <KindsCard lists={kinds} /> },
  ]
    .filter((section) => section !== null && section !== false)
    .map(({ id, title, body }, index) => <Section key={id} id={id} title={title} order={index}>{body}</Section>);

  return (
    <WorkspaceShell current="insights" title="Insights" displayName={displayName} onLogout={onLogout}>
      <main className="library-page insights-page">
        <div className="insights-inner">
          <header className="insights-head">
            <div>
              <h1>Insights</h1>
              <p>Your spending, habits and mood in one place, added up from what you saved.</p>
            </div>

            <div className="insights-picker" role="group" aria-label="Month">
              <button type="button" aria-label="Previous month" onClick={() => setMonth(shiftMonth(month, -1))}>
                <span className="insights-flip"><ArrowRightIcon /></span>
              </button>
              <strong data-testid="insights-month" aria-live="polite">{monthName(month)}</strong>
              <button type="button" aria-label="Next month" disabled={atNow} onClick={() => setMonth(shiftMonth(month, 1))}>
                <ArrowRightIcon />
              </button>
              {!atNow && <button type="button" onClick={() => setMonth(thisMonth)}>This month</button>}
            </div>
          </header>

          {failed.length > 0 && (
            <div className="insights-failed">
              <p role="alert">Could not load {failed.join(" and ")}, so a part of this page is missing.</p>
              <button type="button" onClick={data.retry}>Try again</button>
            </div>
          )}
          {loading && <p className="insights-quiet" role="status">Adding up your month…</p>}
          {records?.capped && <p className="insights-quiet">Only your newest 1,000 records were read, so older days may be missing.</p>}

          {nothing && (
            <section className="insights-card insights-nothing">
              <h2>Nothing to show for {monthName(month)}</h2>
              <p>Save what you spend, train or do in the Tracker, or write in your Journal, and it is added up here.</p>
              <p><Link to="/expenses">Open the Tracker</Link> <Link to="/journal">Open the Journal</Link></p>
            </section>
          )}

          {summary && <UnitSwitch units={units} value={unit} onChange={setUnit} />}
          {tiles.length > 0 && <SummaryTiles tiles={tiles} />}

          {!loading && notable.length > 0 && (
            <section className="insights-card insights-notable" aria-labelledby="insights-notable">
              <h2 id="insights-notable">What stands out</h2>
              <ul>{notable.map((line) => <li key={line}>{line}</li>)}</ul>
            </section>
          )}

          <div className={"insights-grid" + (sections.length === 1 ? " is-single" : "")}>
            {[0, 1].map((side) => (
              <div key={side} className="insights-column">{sections.filter((_, index) => index % 2 === side)}</div>
            ))}
          </div>
        </div>
      </main>
    </WorkspaceShell>
  );
}
