import { useRef, useState, type FormEvent } from "react";
import { UnauthorizedError, deleteRecurring, getRecurring, saveRecurring } from "../api";
import { useLoad } from "../hooks/useLoad";
import { ask } from "../services/confirm";
import { MAX_CATEGORY_CHARS, MAX_UNIT_CHARS, cleanCategory, cleanUnit, parseAmount } from "../services/expenseText";
import { readableDate } from "../services/journalText";
import { localToday } from "../services/localDay";
import { REPEATS, deviceZone, repeatText } from "../services/reminders";
import type { RecurringDraft, RecurringRule } from "../services/recurring";

const FULL = "Paused: you have as many records as fit. Delete some, then resume.";

const state = (one: RecurringRule) =>
  one.stopped ? FULL : one.paused ? "Paused" : one.next ? "Next: " + readableDate(one.next) : "Over";

// What is paid again and again in the open spending list. Saving a rule is the approval for what it will add.
export function RecurringCard({ listId, units, onAdded, onLogout }: {
  listId: string;
  units: string[];
  onAdded: () => void; // a rule that starts today has added its record
  onLogout: () => void;
}) {
  const empty = (): RecurringDraft => ({
    list_id: listId, amount: "", unit: units[0] ?? "", category: "", repeat: "monthly", start: localToday(), end: null, zone: deviceZone(), paused: false,
  });
  const [version, setVersion] = useState(0);
  const load = useLoad("recurring", getRecurring, onLogout, version);
  const newId = useRef(crypto.randomUUID()); // kept until it is saved, so sending twice adds one
  const [editing, setEditing] = useState<string | null>(null);
  const [typed, setTyped] = useState<RecurringDraft | null>(null); // null: nothing typed, so the unit follows the list
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const draft = typed ?? empty();
  const rules = load.status === "ready" ? load.data.filter((one) => one.list_id === listId) : null;
  const set = (change: Partial<RecurringDraft>) => setTyped({ ...draft, ...change });

  const draftOf = (one: RecurringRule): RecurringDraft => ({
    list_id: one.list_id, amount: one.amount, unit: one.unit, category: one.category, repeat: one.repeat, start: one.start, end: one.end,
    zone: one.zone, paused: one.paused,
  });

  const start = (one: RecurringRule | null) => {
    setEditing(one?.id ?? null);
    setError("");
    setTyped(one && draftOf(one));
  };

  const run = async (work: () => Promise<string>, failed: string) => {
    if (busy) return;

    setBusy(true);
    setError("");
    setNotice("");

    try {
      setNotice(await work());
      setVersion((now) => now + 1);
      onAdded();
    } catch (failure) {
      if (failure instanceof UnauthorizedError) onLogout();
      else setError(failure instanceof Error && !failure.message.startsWith("HTTP ") && failure.message !== "Not found." ? failure.message : failed);
    } finally {
      setBusy(false);
    }
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const amount = parseAmount(draft.amount);
    const category = cleanCategory(draft.category);

    if (amount === null) return setError("Enter an amount above 0 with up to 2 decimals.");
    if (!category) return setError("Write what it is for, such as rent.");
    if (!draft.start) return setError("Choose the first day.");
    if (draft.end && draft.end < draft.start) return setError("The last day is before the first.");

    void run(async () => {
      const saved = await saveRecurring(editing ?? newId.current, { ...draft, amount, category, unit: cleanUnit(draft.unit) });
      newId.current = crypto.randomUUID();
      start(null);

      if (editing) return "Saved. It counts from now on; what was added before stays as it is.";
      return saved.next && saved.next <= localToday() ? "Saved. Today's is in your records." : "Saved.";
    }, "Could not save the recurring expense.");
  };

  const pause = (rule: RecurringRule) =>
    run(async () => {
      await saveRecurring(rule.id, { ...draftOf(rule), paused: !rule.paused });
      if (editing === rule.id) start(null);
      return rule.paused ? "Resumed. The days in between are not added." : "Paused.";
    }, "Could not change the recurring expense.");

  const remove = async (one: RecurringRule) => {
    if (!(await ask({ title: "Delete this recurring expense?", text: "Nothing more is added. The records it added stay.", action: "Delete", danger: true }))) return;

    void run(async () => {
      await deleteRecurring(one.id);
      if (editing === one.id) start(null);
      return "Recurring expense deleted.";
    }, "Could not delete the recurring expense.");
  };

  return (
    <section className="journal-card reminders-card" aria-labelledby="recurring-title">
      <div className="journal-card-head"><h2 id="recurring-title">Recurring expenses</h2></div>
      <form className="reminder-form recurring-form" onSubmit={submit} noValidate>
        <div className="expense-field">
          <label htmlFor="recurring-category">What for</label>
          <input id="recurring-category" type="text" autoComplete="off" maxLength={MAX_CATEGORY_CHARS} value={draft.category} onChange={(event) => set({ category: event.target.value })} />
        </div>
        <div className="expense-field">
          <label htmlFor="recurring-amount">Amount each time</label>
          <input id="recurring-amount" type="text" inputMode="decimal" autoComplete="off" value={draft.amount} onChange={(event) => set({ amount: event.target.value })} />
        </div>
        <div className="expense-field">
          <label htmlFor="recurring-unit">Currency or unit</label>
          <input id="recurring-unit" type="text" list="recurring-units" autoComplete="off" placeholder="no unit" maxLength={MAX_UNIT_CHARS} value={draft.unit} onChange={(event) => set({ unit: event.target.value })} />
          <datalist id="recurring-units">{units.map((item) => <option key={item} value={item} />)}</datalist>
        </div>
        <div className="expense-field">
          <label htmlFor="recurring-repeat">How often</label>
          <select id="recurring-repeat" value={draft.repeat} onChange={(event) => set({ repeat: event.target.value as RecurringDraft["repeat"] })}>
            {REPEATS.filter((one) => one.value !== "none").map((one) => <option key={one.value} value={one.value}>{one.label}</option>)}
          </select>
        </div>
        <div className="expense-field">
          <label htmlFor="recurring-start">First day</label>
          <input id="recurring-start" type="date" value={draft.start} onChange={(event) => set({ start: event.target.value })} />
        </div>
        <div className="expense-field">
          <label htmlFor="recurring-end">Last day (optional)</label>
          <input id="recurring-end" type="date" min={draft.start} value={draft.end ?? ""} onChange={(event) => set({ end: event.target.value || null })} />
        </div>
        <div className="reminder-actions">
          <button type="submit" className="lib-upload" disabled={busy}>{busy ? "Saving…" : editing ? "Save changes" : "Add recurring expense"}</button>
          {editing && <button type="button" className="expense-cancel" onClick={() => start(null)}>Cancel</button>}
        </div>
        {error && <p className="memory-error" role="alert">{error}</p>}
      </form>
      {notice && <p className="journal-restore" role="status">{notice}</p>}
      {load.status === "error" ? (
        <p className="memory-error" role="status">
          Recurring expenses could not be loaded. <button type="button" className="doc-link" onClick={() => setVersion((now) => now + 1)}>Load them again</button>
        </p>
      ) : rules === null ? (
        <p className="journal-empty">Loading recurring expenses…</p>
      ) : rules.length === 0 ? (
        <p className="journal-empty">None in this list yet. Rent and subscriptions are added to your records by themselves.</p>
      ) : (
        <ul className="reminder-list">
          {rules.map((one) => (
            <li key={one.id} className={one.next && !one.paused ? "" : "is-over"}>
              <div>
                <strong>{one.category}: {one.amount} {one.unit}</strong>
                <small>{repeatText(one.repeat)}{one.end && ", until " + readableDate(one.end)}. {state(one)}</small>
              </div>
              {one.next && (
                <button type="button" className="doc-link" disabled={busy} aria-label={(one.paused ? "Resume: " : "Pause: ") + one.category} onClick={() => void pause(one)}>
                  {one.paused ? "Resume" : "Pause"}
                </button>
              )}
              <button type="button" className="doc-link" aria-label={"Change: " + one.category} onClick={() => { setNotice(""); start(one); document.getElementById("recurring-category")?.focus(); }}>Change</button>
              <button type="button" className="doc-link" aria-label={"Delete: " + one.category} onClick={() => void remove(one)}>Delete</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
