import { useCallback, useEffect, useRef, useState } from "react";
import { UnauthorizedError, deleteRecord, getRecordTotals, getRecordUnits, getRecords, saveRecord } from "../api";
import type { ExpenseRecord, ExpenseTotal } from "../types";
import { ExpenseForm } from "../components/ExpenseForm";
import { ExpenseTotals } from "../components/ExpenseTotals";
import { WorkspaceShell } from "../components/WorkspaceShell";
import { cleanCategory, formatAmount } from "../services/expenseText";
import { dateRange, localDate, readableDate, type DateFilter } from "../services/journalText";

const SHOWN = 200; // the newest records listed; the totals always cover all of them
const ALL_FROM = "1970-01-01";
const ALL_TO = "9999-12-31";
const CATEGORY_DELAY_MS = 250;

const FILTERS: { id: DateFilter; label: string }[] = [
  { id: "all", label: "All" },
  { id: "week", label: "This week" },
  { id: "month", label: "This month" },
];

interface Listed { items: ExpenseRecord[]; total: number; matched: number }

export function ExpensePage({ displayName, onLogout }: { displayName: string; onLogout: () => void }) {
  const [filter, setFilter] = useState<DateFilter>("all");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [categoryText, setCategoryText] = useState("");
  const [category, setCategory] = useState("");
  const [list, setList] = useState<Listed | null>(null);
  const [totals, setTotals] = useState<ExpenseTotal[] | null>(null);
  const [units, setUnits] = useState<string[]>([]);
  const [editing, setEditing] = useState<ExpenseRecord | null>(null);
  const [formKey, setFormKey] = useState(0);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [loadError, setLoadError] = useState("");
  const [notice, setNotice] = useState("");
  const [today] = useState(() => localDate(new Date()));
  const savingRef = useRef(false);
  const wanted = useRef(0); // the latest range the user chose to see
  const logoutRef = useRef(onLogout);

  useEffect(() => {
    logoutRef.current = onLogout;
  }, [onLogout]);

  const signedOut = useCallback((failure: unknown) => {
    if (!(failure instanceof UnauthorizedError)) return false;
    logoutRef.current();
    return true;
  }, []);

  // Your own dates win over the buttons
  const custom = from !== "" || to !== "";
  const range = custom ? { from: from || undefined, to: to || undefined } : dateRange(filter, new Date());
  const rangeFrom = range.from;
  const rangeTo = range.to;
  const rangeLabel = custom ? "your dates" : filter === "all" ? "all time" : filter === "week" ? "this week" : "this month";

  const load = useCallback(() => {
    const turn = ++wanted.current;

    Promise.all([
      getRecords({ from: rangeFrom, to: rangeTo, category: category || undefined, limit: SHOWN }),
      getRecordTotals({ from: rangeFrom ?? ALL_FROM, to: rangeTo ?? ALL_TO, category: category || undefined }),
    ])
      .then(([records, sums]) => {
        if (turn !== wanted.current) return;

        setList(records);
        setTotals(sums);
        setLoadError("");
      })
      .catch((failure: unknown) => {
        if (signedOut(failure) || turn !== wanted.current) return;
        setLoadError("Could not load your records. Please try again.");
      });
  }, [rangeFrom, rangeTo, category, signedOut]);

  useEffect(() => {
    load();
  }, [load]);

  const loadUnits = useCallback(() => {
    getRecordUnits().then(setUnits).catch((failure: unknown) => {
      signedOut(failure); // suggestions are optional: any other failure leaves the list as it was
    });
  }, [signedOut]);

  useEffect(() => {
    loadUnits();
  }, [loadUnits]);

  useEffect(() => {
    const timer = window.setTimeout(() => setCategory(cleanCategory(categoryText)), CATEGORY_DELAY_MS);
    return () => window.clearTimeout(timer);
  }, [categoryText]);

  const save = async (id: string, record: Omit<ExpenseRecord, "id">) => {
    if (savingRef.current) return;

    savingRef.current = true;
    setSaving(true);
    setError("");
    setNotice("");

    try {
      await saveRecord(id, record);
      setEditing(null);
      setFormKey((key) => key + 1);
      setNotice(editing ? "Changes saved." : "Record saved.");
      load();
      loadUnits();
    } catch (failure) {
      if (!signedOut(failure)) setError(failure instanceof Error ? failure.message : "Could not save the record.");
    } finally {
      savingRef.current = false;
      setSaving(false);
    }
  };

  const remove = async (record: ExpenseRecord) => {
    if (!window.confirm("Delete this record? This cannot be undone.")) return;

    setError("");
    setNotice("");

    try {
      await deleteRecord(record.id);

      if (editing?.id === record.id) {
        setEditing(null);
        setFormKey((key) => key + 1);
      }

      setNotice("Record deleted.");
      load();
    } catch (failure) {
      if (!signedOut(failure)) setError(failure instanceof Error ? failure.message : "Could not delete the record.");
    }
  };

  const edit = (record: ExpenseRecord) => {
    setEditing(record);
    setFormKey((key) => key + 1);
    setError("");
    setNotice("");
  };

  return (
    <WorkspaceShell current="expenses" title="Expense Tracker" displayName={displayName} onLogout={onLogout}>
      <main className="library-page journal-page">
        <div className="journal-inner">
          <header className="journal-head">
            <div>
              <span className="journal-kicker">YOUR NUMBERS</span>
              <h1>Expense Tracker</h1>
              <p>Log what you spend, do or read, and see the totals. You can also log in chat, for example "Spent 450 on lunch".</p>
            </div>
          </header>

          <section className="journal-card" aria-label={editing ? "Change record" : "Add a record"}>
            <div className="journal-card-head"><h2>{editing ? "Change record" : "Add a record"}</h2></div>
            <ExpenseForm
              key={formKey}
              units={units}
              editing={editing}
              today={today}
              saving={saving}
              error={error}
              onSave={save}
              onCancel={() => { setEditing(null); setFormKey((key) => key + 1); setError(""); }}
            />
            {notice && <p className="journal-restore" role="status">{notice}</p>}
          </section>

          <div className="journal-filters" role="group" aria-label="Filter by date">
            <span aria-hidden="true">Date</span>
            {FILTERS.map((item) => (
              <button key={item.id} type="button" aria-pressed={filter === item.id && !custom}
                onClick={() => { setFilter(item.id); setFrom(""); setTo(""); }}>
                {item.label}
              </button>
            ))}
          </div>
          <div className="expense-filter-row">
            <div className="expense-field">
              <label htmlFor="expense-from">From</label>
              <input id="expense-from" type="date" value={from} max={to || undefined} onChange={(event) => setFrom(event.target.value)} />
            </div>
            <div className="expense-field">
              <label htmlFor="expense-to">To</label>
              <input id="expense-to" type="date" value={to} min={from || undefined} onChange={(event) => setTo(event.target.value)} />
            </div>
            <div className="expense-field">
              <label htmlFor="expense-filter-category">Filter by category</label>
              <input id="expense-filter-category" type="text" maxLength={40} autoComplete="off"
                value={categoryText} onChange={(event) => setCategoryText(event.target.value)} />
            </div>
          </div>

          <ExpenseTotals totals={totals} label={rangeLabel} />

          <section className="journal-card" aria-label="Records">
            <div className="journal-card-head">
              <h2>Records</h2>
              {list && <span>{list.matched === 1 ? "1 record" : list.matched + " records"}</span>}
            </div>
            {loadError && <p className="memory-error" role="status">{loadError}</p>}
            {list === null ? (
              !loadError && <p className="journal-empty">Loading…</p>
            ) : list.items.length === 0 ? (
              <p className="journal-empty">
                {list.total === 0 ? "No records yet. Add your first one above." : "No records match these filters."}
              </p>
            ) : (
              <ul className="expense-list">
                {list.items.map((record) => (
                  <li key={record.id}>
                    <div className="expense-list-main">
                      <strong>{formatAmount(record.amount) + (record.unit ? " " + record.unit : "")}</strong>
                      <span>{record.category}</span>
                    </div>
                    <time dateTime={record.entryDate}>{readableDate(record.entryDate)}</time>
                    <div className="expense-list-actions">
                      <button type="button" onClick={() => edit(record)}>Edit</button>
                      <button type="button" onClick={() => void remove(record)}>Delete</button>
                    </div>
                  </li>
                ))}
              </ul>
            )}
            {list && list.matched > list.items.length && (
              <p className="journal-empty">Showing the newest {list.items.length} of {list.matched}. The totals cover all of them.</p>
            )}
          </section>
        </div>
      </main>
    </WorkspaceShell>
  );
}
