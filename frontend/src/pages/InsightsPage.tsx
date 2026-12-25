import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { ArrowRightIcon } from "../components/Icons";
import { BarList } from "../components/insights/BarList";
import { BudgetsCard } from "../components/insights/BudgetsCard";
import { KindsCard } from "../components/insights/KindsCard";
import { DayPanel } from "../components/insights/DayPanel";
import { MoneySection } from "../components/insights/MoneySection";
import { MonthCalendar } from "../components/insights/MonthCalendar";
import { MoodCard } from "../components/insights/MoodCard";
import { WorkspaceShell } from "../components/WorkspaceShell";
import { isCurrency } from "../services/currencies";
import { activityDays, trainingRows } from "../services/insightsActivity";
import { kindsSummary, thingTiles } from "../services/insightsKinds";
import { MIN_WEEKS, moodBetween, weeklyMood } from "../services/insightsMood";
import { periodOf, within } from "../services/insightsPeriod";
import { spendingOf, spendingSummary, spendingUnits } from "../services/insightsSpending";
import { MIN_MOOD_DAYS, daysHeadline, moodSentence, plural, type Counted } from "../services/insightsSummary";
import { monthOf, shiftMonth, type Month } from "../services/journalStats";
import { localDate } from "../services/journalText";
import { monthName } from "../services/monthLabel";
import { describeWorkout } from "../services/workoutStats";
import { useInsightsData, type Load } from "./useInsightsData";

const sameMonth = (a: Month, b: Month) => a.year === b.year && a.month === b.month;
const ready = <T,>(load: Load<T>): T | null => (load.status === "ready" ? load.data : null);

// A question the page answers, with one small button that says where its numbers come from
function Section({ id, title, info, children }: { id: string; title: string; info: string; children: ReactNode }) {
  const [open, setOpen] = useState(false);

  return (
    <section className="insights-card" aria-labelledby={"insights-" + id}>
      <div className="insights-title">
        <h2 id={"insights-" + id}>{title}</h2>
        <button type="button" className="insights-info" aria-label={`How ${title} is worked out`} aria-expanded={open} onClick={() => setOpen(!open)}>
          <span aria-hidden="true">i</span>
        </button>
      </div>
      {open && <p className="insights-quiet">{info}</p>}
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
  const [chosenDay, setDay] = useState<string | null>(null);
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
  const training = workoutIds && records ? trainingRows(records.items, workoutIds, period) : [];
  const written = days?.filter((day) => day.count > 0).map((day) => day.date) ?? [];
  const wrote = written.length > 0 ? count(written) : null;
  const hasMood = Boolean(days?.some((day) => day.mood));
  const things = spending ? thingTiles(spending.things, period) : [];
  const kinds = [
    ...(lists && records ? kindsSummary(lists, records.items, period) : []),
    ...(things.length > 0 ? [{ listId: "things", name: "From your spending lists", tiles: things }] : []),
  ];

  // The calendar opens on the newest day with a mark, so there is something to read at once
  const calendar = activityDays(records?.items ?? [], workoutIds ?? new Set(), days ?? [], month, spending?.counted);
  const marked = calendar.filter((entry) => entry.day <= today && (entry.spent || entry.trained || entry.wrote));
  const day = calendar.some((entry) => entry.day === chosenDay) ? chosenDay : (marked.at(-1)?.day ?? null);

  const name = monthName(month);
  const unnamed = spending?.unnamed.filter((record) => within(record.entryDate, period.from, period.to)).length ?? 0;
  const moodNow = days ? moodBetween(days, period.from, period.to) : null;
  const mood = days && moodNow ? moodSentence(moodNow, moodBetween(days, period.beforeFrom, period.beforeTo), period) : null;
  const moodChart = Boolean(days && weeklyMood(days).length >= MIN_WEEKS);
  // A budget in packets is a quantity, not money
  const isThing = (card: { unit: string }) => Boolean(card.unit.trim()) && !isCurrency(card.unit);
  const moneyBudgets = budgets.filter((card) => !isThing(card));
  const thingBudgets = budgets.filter(isThing);
  const tracked = kinds.length > 0 || thingBudgets.length > 0;
  const same = period.whole ? "the whole month before" : "the same days of last month";

  const sections = [
    (summary || unnamed > 0 || moneyBudgets.length > 0) && (
      <Section
        key="money" id="money" title="Money"
        info={`Everything in your spending lists ${period.whole ? "that month" : "from the 1st up to today"} that has a currency, compared with ${same}. Checklist items count once you tick them. Currencies are never added together, and amounts such as packets are under Habits.`}
      >
        <MoneySection
          spending={spending} summary={summary} units={units} unit={unit} onUnit={setUnit} period={period} month={month}
          unnamed={unnamed} budgets={moneyBudgets} budgetsNow={atNow}
        />
      </Section>
    ),
    (trained || tracked) && (
      <Section
        key="habits" id="habits" title="Habits"
        info={`Days with something in a workout list, compared with ${same}, and what your other lists come to. A longest run looks back 90 days at most.`}
      >
        {trained && <p className="insights-headline">{daysHeadline("trained", trained, period, name)}</p>}
        {training.length > 0 && (
          <BarList
            key={period.from} rows={training.map((row) => ({ title: row.exercise, value: plural(row.days, "day", "days"), size: row.days, entries: row.entries }))}
            label="Training by exercise" what="exercises" tone="trained" describe={(entry) => describeWorkout(entry) || "Done"}
          />
        )}
        {tracked && (
          <div>
            <h3>Things you track</h3>
            {kinds.length > 0 && <KindsCard lists={kinds} />}
            {thingBudgets.length > 0 && <BudgetsCard budgets={thingBudgets} />}
          </div>
        )}
      </Section>
    ),
    days && (wrote || hasMood) && (
      <Section
        key="journal" id="journal" title="Journal and mood"
        info={`Days with a journal entry, compared with ${same}. Mood is the average of the moods in your journal, from 1 (very low) to 5 (great). The chart covers the 90 days up to the end of the month, and a pattern is mentioned only when enough days show it.`}
      >
        {wrote && <p className="insights-headline">{daysHeadline("wrote", wrote, period, name)}</p>}
        {mood && <p className="insights-line">{mood}</p>}
        {!mood && moodNow && atNow && (
          <p className="insights-quiet">
            Mood: log {plural(MIN_MOOD_DAYS - moodNow.days, "more day", "more days")} to see this. <Link to="/journal">Open the Journal</Link>
          </p>
        )}
        {moodChart && <MoodCard days={days} trainingDays={trainingDays} />}
      </Section>
    ),
  ].filter(Boolean);
  const nothing = !loading && failed.length === 0 && sections.length === 0;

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

          {!loading && (
            <section className="insights-card insights-month" aria-labelledby="insights-calendar">
              <div>
                <h2 id="insights-calendar">Your month, day by day</h2>
                <p className="insights-quiet">Choose a day to see what you saved.</p>
                <MonthCalendar key={period.from} days={calendar} month={month} today={today} selected={day} onSelect={setDay} />
              </div>
              {day ? (
                <DayPanel
                  key={day} day={day} records={records?.items ?? []} lists={lists ?? []} spentIds={new Set(spending?.counted.map((record) => record.id))}
                  written={days?.find((entry) => entry.date === day)?.count ?? 0} onLogout={onLogout}
                />
              ) : <p className="insights-day insights-quiet">Nothing is marked in {name} yet. A day gets a mark when you spend, train or write.</p>}
            </section>
          )}

          {nothing && (
            <section className="insights-card insights-nothing">
              <h2>Nothing to show for {monthName(month)}</h2>
              <p>Save what you spend, train or do in the Tracker, or write in your Journal, and it is added up here.</p>
              <p><Link to="/expenses">Open the Tracker</Link> <Link to="/journal">Open the Journal</Link></p>
            </section>
          )}

          {sections}
        </div>
      </main>
    </WorkspaceShell>
  );
}
