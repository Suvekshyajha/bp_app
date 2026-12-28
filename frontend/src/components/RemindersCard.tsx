import { useEffect, useRef, useState, type FormEvent } from "react";
import { useLocation } from "react-router-dom";
import { UnauthorizedError, deleteReminder, saveReminder } from "../api";
import { useReminders } from "../hooks/useReminders";
import { ask } from "../services/confirm";
import { localToday } from "../services/localDay";
import { REPEATS, deviceZone, momentText, remindersChanged, repeatText, type Reminder, type ReminderDraft, type Repeat } from "../services/reminders";

const MAX_CHARS = 200;
const empty = (): ReminderDraft => ({ text: "", day: localToday(), time: "", zone: deviceZone(), repeat: "none", email: false });

// The reminders on the Tracker page: a form, what is to come and what is over
export function RemindersCard({ onLogout }: { onLogout: () => void }) {
  const load = useReminders(onLogout);
  const { hash } = useLocation();
  const card = useRef<HTMLElement>(null);
  const newId = useRef(crypto.randomUUID()); // kept until it is saved, so sending twice adds one
  const [editing, setEditing] = useState<Reminder | null>(null);
  const [draft, setDraft] = useState(empty);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const all = load.status === "ready" ? load.data.reminders : null;
  const mail = load.status === "ready" && load.data.email_available;

  useEffect(() => {
    if (hash === "#reminders") card.current?.scrollIntoView?.({ block: "start" });
  }, [hash]);

  const set = (change: Partial<ReminderDraft>) => setDraft((now) => ({ ...now, ...change }));

  const start = (one: Reminder | null) => {
    setEditing(one);
    setError("");
    setDraft(one ? { text: one.text, day: one.day, time: one.time, zone: one.zone, repeat: one.repeat, email: one.email && mail } : empty());
  };

  const fail = (failure: unknown, text: string) => {
    if (failure instanceof UnauthorizedError) onLogout();
    else setError(failure instanceof Error && !failure.message.startsWith("HTTP ") ? failure.message : text);
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (saving) return;

    setNotice("");
    if (!draft.text.trim()) return setError("Write what you want to be reminded of.");
    if (!draft.day || !draft.time) return setError("Choose a day and a time.");

    setSaving(true);
    setError("");

    try {
      const saved = await saveReminder(editing?.id ?? newId.current, draft);
      newId.current = crypto.randomUUID();
      start(null);
      setNotice(saved.next_at ? "Saved. Next: " + momentText(saved.next_at) : "Saved.");
      remindersChanged();
    } catch (failure) {
      fail(failure, "Could not save the reminder.");
    } finally {
      setSaving(false);
    }
  };

  const remove = async (one: Reminder) => {
    if (!(await ask({ title: "Delete this reminder?", text: "This cannot be undone.", action: "Delete", danger: true }))) return;

    setNotice("");
    setError("");

    try {
      await deleteReminder(one.id);
      if (editing?.id === one.id) start(null);
      setNotice("Reminder deleted.");
      remindersChanged();
    } catch (failure) {
      fail(failure, "Could not delete the reminder.");
    }
  };

  return (
    <section ref={card} id="reminders" className="journal-card reminders-card" aria-labelledby="reminders-title">
      <div className="journal-card-head">
        <h2 id="reminders-title">Reminders</h2>
        {all && all.length > 0 && <span>{all.filter((one) => one.next_at).length} to come</span>}
      </div>
      <form className="reminder-form" onSubmit={submit} noValidate>
        <div className="expense-field reminder-what">
          <label htmlFor="reminder-text">{editing ? "Change reminder" : "Remind me to"}</label>
          <input id="reminder-text" type="text" maxLength={MAX_CHARS} autoComplete="off" value={draft.text} onChange={(event) => set({ text: event.target.value })} />
        </div>
        <div className="expense-field">
          <label htmlFor="reminder-day">{draft.repeat === "none" ? "Day" : "From"}</label>
          <input id="reminder-day" type="date" value={draft.day} onChange={(event) => set({ day: event.target.value })} />
        </div>
        <div className="expense-field">
          <label htmlFor="reminder-time">Time</label>
          <input id="reminder-time" type="time" value={draft.time} onChange={(event) => set({ time: event.target.value })} />
        </div>
        <div className="expense-field">
          <label htmlFor="reminder-repeat">Repeat</label>
          <select id="reminder-repeat" value={draft.repeat} onChange={(event) => set({ repeat: event.target.value as Repeat })}>
            {REPEATS.map((one) => <option key={one.value} value={one.value}>{one.label}</option>)}
          </select>
        </div>
        <div className="reminder-actions">
          <button type="submit" className="lib-upload" disabled={saving}>{saving ? "Saving…" : editing ? "Save changes" : "Add reminder"}</button>
          {editing && <button type="button" className="expense-cancel" onClick={() => start(null)}>Cancel</button>}
        </div>
        {mail && (
          <label className="reminder-mail">
            <input type="checkbox" checked={draft.email} onChange={(event) => set({ email: event.target.checked })} /> Also send it to my email address
          </label>
        )}
        {draft.zone !== deviceZone() && <p className="reminder-zone">The time is that of {draft.zone.replaceAll("_", " ")}.</p>}
        {error && <p className="memory-error" role="alert">{error}</p>}
      </form>
      {notice && <p className="journal-restore" role="status">{notice}</p>}
      {load.status === "error" ? (
        <p className="memory-error" role="status">
          Reminders could not be loaded. <button type="button" className="doc-link" onClick={remindersChanged}>Load reminders again</button>
        </p>
      ) : all === null ? (
        <p className="journal-empty">Loading reminders…</p>
      ) : all.length === 0 ? (
        <p className="journal-empty">No reminders yet.</p>
      ) : (
        <ul className="reminder-list">
          {all.map((one) => (
            <li key={one.id} className={one.next_at ? "" : "is-over"}>
              <div>
                <strong>{one.text}</strong>
                <small>
                  {one.next_at ? momentText(one.next_at) : "Over, " + momentText(one.due_at ?? one.day)}
                  {one.repeat !== "none" && ", " + repeatText(one.repeat).toLowerCase()}
                  {one.email && ", also by email"}
                </small>
              </div>
              <button type="button" className="doc-link" aria-label={"Change: " + one.text} onClick={() => { setNotice(""); start(one); document.getElementById("reminder-text")?.focus(); }}>Change</button>
              <button type="button" className="doc-link" aria-label={"Delete: " + one.text} onClick={() => void remove(one)}>Delete</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
