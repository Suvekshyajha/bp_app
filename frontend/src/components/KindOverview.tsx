import type { ExpenseRecord, TrackerList } from "../types";
import { habitSummary, measureSummary, readingSummary } from "../services/listKinds";
import { readableDate } from "../services/journalText";

type Kind = Extract<TrackerList["kind"], "habit" | "total" | "average" | "reading">;

const days = (count: number) => `${count} ${count === 1 ? "day" : "days"}`;
const shortDay = (day: string) => {
  const [year, month, date] = day.split("-").map(Number);

  return new Date(year, month - 1, date).toLocaleDateString(undefined, { day: "numeric", month: "short" });
};
const withUnit = (value: string, unit: string) => value + (unit ? " " + unit : "");

// What a habit, water-style, sleep-style or reading list shows above its records. Everything is worked out in the
// browser from the saved records (services/listKinds), so it matches what the records service holds.
export function KindOverview({
  kind, records, capped, today, onMarkDone,
}: { kind: Kind; records: ExpenseRecord[] | null; capped: boolean; today: string; onMarkDone: (habit: string) => void }) {
  if (records === null) return <p className="journal-empty" role="status">Loading…</p>;

  return (
    <section className="journal-card kind-overview" aria-label="Summary">
      <div className="journal-card-head"><h2>{kind === "habit" ? "Habits" : kind === "reading" ? "Reading" : "This week"}</h2></div>

      {capped && <p className="field-hint">Only the newest 1000 records were read, so older days may be missing.</p>}

      {kind === "habit" && <Habits records={records} today={today} onMarkDone={onMarkDone} />}
      {(kind === "total" || kind === "average") && <Measures kind={kind} records={records} today={today} />}
      {kind === "reading" && <Reading records={records} today={today} />}
    </section>
  );
}

function Habits({ records, today, onMarkDone }: { records: ExpenseRecord[]; today: string; onMarkDone: (habit: string) => void }) {
  const rows = habitSummary(records, today);

  if (rows.length === 0) return <p className="journal-empty">No habits yet. Add one above, for example "meditate".</p>;

  return (
    <ul className="kind-habits">
      {rows.map((row) => (
        <li key={row.name} aria-label={row.name} className="kind-habit">
          <strong>{row.name}</strong>
          <span>Current streak: {days(row.current)}</span>
          <span>Best streak: {days(row.best)}</span>
          <span>{days(row.doneThisMonth)} this month</span>
          {row.doneToday
            ? <span className="kind-done">✓ Done today</span>
            : <button type="button" className="lib-upload" aria-label={`Mark as done: ${row.name}`} onClick={() => onMarkDone(row.name)}>Mark as done</button>}
        </li>
      ))}
    </ul>
  );
}

function Measures({ kind, records, today }: { kind: "total" | "average"; records: ExpenseRecord[]; today: string }) {
  const rows = measureSummary(records, kind, today);

  if (rows.length === 0) return <p className="journal-empty">Nothing logged yet. Add your first record above.</p>;

  return (
    <div className="kind-measures">
      {rows.map((row) => {
        const part = (value: string | null) => (value === null ? "nothing logged" : withUnit(value, row.unit));
        const top = Math.max(...row.perDay.map((entry) => Number(entry.value)), 0);

        return (
          <div key={row.unit} className="kind-measure">
            <h3>{row.unit || "no unit"}</h3>
            <p className="insights-sentence">
              {kind === "total"
                ? `This week: ${part(row.thisWeek)} · last week: ${part(row.lastWeek)}`
                : `Average a day this week: ${part(row.thisWeek)} · last week: ${part(row.lastWeek)}`}
            </p>
            <ul className="kind-bars" aria-label={`Last 14 days in ${row.unit || "no unit"}`}>
              {row.perDay.map((entry) => (
                <li key={entry.day}>
                  <span className="kind-bar" aria-hidden="true" style={{ height: (top > 0 ? Math.max(4, (100 * Number(entry.value)) / top) : 4) + "%" }} />
                  <span className="sr-only">{shortDay(entry.day)}: {withUnit(entry.value, row.unit)}</span>
                </li>
              ))}
            </ul>
            {row.perDay.length > 0 && (
              <p className="insights-ends" aria-hidden="true">
                <span>{shortDay(row.perDay[0].day)}</span><span>{shortDay(row.perDay[row.perDay.length - 1].day)}</span>
              </p>
            )}
          </div>
        );
      })}
    </div>
  );
}

function Reading({ records, today }: { records: ExpenseRecord[]; today: string }) {
  const summary = readingSummary(records, today);

  if (summary.titles.length === 0) return <p className="journal-empty">No books yet. Add the first one you finished above.</p>;

  return (
    <>
      <p className="insights-sentence">
        {summary.thisYear} {summary.thisYear === 1 ? "book" : "books"} this year · {summary.thisMonth} this month
      </p>
      <ul className="kind-books">
        {summary.titles.slice(0, 12).map((book) => (
          <li key={book.id}><span className="kind-title">{book.title}</span> <time dateTime={book.day}>{readableDate(book.day)}</time></li>
        ))}
      </ul>
    </>
  );
}
