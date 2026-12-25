import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { getJournal } from "../../api";
import { useLoad } from "../../hooks/useLoad";
import { longDay } from "../../services/insightsPeriod";
import { capital, money, plural } from "../../services/insightsSummary";
import { describeWorkout } from "../../services/workoutStats";
import type { ExpenseRecord, TrackerList } from "../../types";

const MOST_ENTRIES = 20; // journal entries of one day

function Group({ mark, title, children }: { mark?: string; title: string; children: ReactNode }) {
  return (
    <div role="group" aria-label={title}>
      <h3>{mark && <i className={"mark mark-" + mark} aria-hidden="true" />} {title}</h3>
      <ul className="insights-entries">{children}</ul>
    </div>
  );
}

const line = (key: string, name: string, value: string) => <li key={key}><span>{capital(name)}</span><b>{value}</b></li>;

// A habit is 1 and a book is 1: the number says nothing there
const amountOf = (record: ExpenseRecord, list: TrackerList | undefined) => {
  if (list?.kind === "habit") return "Done";
  if (list?.kind === "reading") return "Finished";

  return money(record.amount, record.unit) + (list?.checklist && !record.done ? " (not ticked)" : "");
};

// Bought, but nobody can say for how much
const withoutPrice = (record: ExpenseRecord) =>
  Number(record.amount) > 0 ? money(record.amount, record.unit) + (record.unit.trim() ? ", no price" : ", no currency") : "No price";

// Everything saved on one day. The records are already on the page; the journal is asked for that day only.
export function DayPanel({ day, records, lists, spentIds, written, missing = "", onLogout }: {
  day: string;
  records: ExpenseRecord[]; // of any day
  lists: TrackerList[];
  spentIds: ReadonlySet<string>; // the records that count as money spent
  written: number; // journal entries that day
  missing?: string; // what could not be loaded, in words
  onLogout: () => void;
}) {
  const [attempt, setAttempt] = useState(0);
  const journal = useLoad(written > 0 ? `${day}:${attempt}:${written}` : null, () => getJournal({ from: day, to: day, limit: MOST_ENTRIES }), onLogout);
  const byId = new Map(lists.map((entry) => [entry.id, entry]));
  const listOf = (record: ExpenseRecord) => byId.get(record.listId ?? "");
  const mine = records.filter((record) => record.entryDate === day);
  const trained = mine.filter((record) => listOf(record)?.kind === "workout");
  const spent = mine.filter((record) => spentIds.has(record.id));
  const bought = mine.filter((record) => {
    const list = listOf(record);

    return list?.kind === "spending" && !spent.includes(record) && (!list.checklist || record.done);
  });
  const other = mine.filter((record) => !trained.includes(record) && !spent.includes(record) && !bought.includes(record));

  return (
    <section className="insights-day" aria-labelledby="insights-day">
      <h2 id="insights-day" aria-live="polite">{longDay(day)}</h2>

      {missing && <p className="insights-quiet">Not loaded: {missing}. Something you saved on this day may be missing here.</p>}
      {!missing && mine.length === 0 && written === 0 && (
        <p className="insights-quiet">
          Nothing saved on this day. <Link to="/expenses">Open the Tracker</Link> <Link to="/journal">Open the Journal</Link>
        </p>
      )}
      {spent.length > 0 && <Group mark="spent" title="Spent">{spent.map((record) => line(record.id, record.category, amountOf(record, undefined)))}</Group>}
      {bought.length > 0 && <Group title="Bought, not in your total">{bought.map((record) => line(record.id, record.category, withoutPrice(record)))}</Group>}
      {trained.length > 0 && <Group mark="trained" title="Trained">{trained.map((record) => line(record.id, record.category, describeWorkout(record) || "Done"))}</Group>}
      {other.length > 0 && (
        <Group title="Also saved">{other.map((record) => line(record.id, record.category, amountOf(record, listOf(record))))}</Group>
      )}
      {written > 0 && (
        <Group mark="wrote" title="Wrote">
          {journal.status === "loading" && <li role="status">Opening {plural(written, "entry", "entries")}…</li>}
          {journal.status === "error" && (
            <li><span role="alert">Could not open your journal.</span> <button type="button" className="insights-more" onClick={() => setAttempt(attempt + 1)}>Try again</button></li>
          )}
          {journal.status === "ready" && journal.data.items.map((entry) => (
            <li key={entry.id} className="insights-written">
              <strong>{entry.title || "No title"}</strong>
              <p>{entry.preview}</p>
            </li>
          ))}
        </Group>
      )}
    </section>
  );
}
