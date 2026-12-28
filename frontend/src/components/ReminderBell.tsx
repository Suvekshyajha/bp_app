import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { UnauthorizedError, seeReminder } from "../api";
import { useReminders } from "../hooks/useReminders";
import { dueOnes, momentText, remindersChanged, type Reminder } from "../services/reminders";
import { BellIcon } from "./Icons";

const SHOWN_MS = 12_000;
const keyOf = (one: Reminder) => one.id + " " + one.due_at;

// The bell in the top bar of every page: how many reminders went off and were not ticked, and what they say
export function ReminderBell({ onLogout }: { onLogout: () => void }) {
  const load = useReminders(onLogout);
  const box = useRef<HTMLDetailsElement>(null);
  const known = useRef<Set<string> | null>(null); // null until the first answer: what waited already is only counted
  const [open, setOpen] = useState(false);
  const [fresh, setFresh] = useState<Reminder[]>([]);
  const [failed, setFailed] = useState(false);
  const all = load.status === "ready" ? load.data.reminders : null;
  const due = all ? dueOnes(all) : [];

  useEffect(() => {
    if (!all) return;

    const now = dueOnes(all);
    const before = known.current;
    known.current = new Set(now.map(keyOf));

    if (before) {
      const added = now.filter((one) => !before.has(keyOf(one)));
      if (added.length > 0) setFresh(added);
    }
  }, [all]);

  useEffect(() => {
    if (fresh.length === 0) return;

    const timer = window.setTimeout(() => setFresh([]), SHOWN_MS);
    return () => window.clearTimeout(timer);
  }, [fresh]);

  useEffect(() => {
    if (!open) return;

    const close = () => {
      if (box.current) box.current.open = false;
    };
    const onPointer = (event: PointerEvent) => {
      if (!box.current?.contains(event.target as Node)) close();
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || document.querySelector("dialog[open]")) return;

      close();
      box.current?.querySelector("summary")?.focus();
    };

    document.addEventListener("pointerdown", onPointer);
    document.addEventListener("keydown", onKey);

    return () => {
      document.removeEventListener("pointerdown", onPointer);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const done = async (one: Reminder) => {
    setFailed(false);

    try {
      await seeReminder(one.id, one.due_at!);
      box.current?.querySelector("summary")?.focus(); // the button that had the focus is about to go
      remindersChanged();
    } catch (error) {
      if (error instanceof UnauthorizedError) onLogout();
      else setFailed(true);
    }
  };

  const label = due.length === 0 ? "Reminders" : `Reminders, ${due.length} due`;

  return (
    <>
      <details
        ref={box}
        className="reminder-bell"
        onToggle={(event) => {
          setOpen(event.currentTarget.open);
          if (event.currentTarget.open) setFresh([]);
        }}
      >
        <summary aria-label={label} title={label}>
          <BellIcon />
          {due.length > 0 && <span className="reminder-count" aria-hidden="true">{due.length > 9 ? "9+" : due.length}</span>}
        </summary>
        <div className="reminder-panel">
          {load.status === "error" ? (
            <p>Reminders could not be loaded.</p>
          ) : all === null ? (
            <p>Loading reminders…</p>
          ) : due.length === 0 ? (
            <p>Nothing is due.</p>
          ) : (
            <ul>
              {due.map((one) => (
                <li key={keyOf(one)}>
                  <div><strong>{one.text}</strong><small>{momentText(one.due_at!)}{one.late && " (late)"}</small></div>
                  <button type="button" aria-label={"Done: " + one.text} onClick={() => void done(one)}>Done</button>
                </li>
              ))}
            </ul>
          )}
          {failed && <p className="memory-error" role="alert">That did not work. Please try again.</p>}
          <Link to="/expenses#reminders" onClick={() => { if (box.current) box.current.open = false; }}>All reminders</Link>
        </div>
      </details>
      <div className="reminder-now" aria-live="polite">
        {fresh.map((one) => <p key={keyOf(one)}><BellIcon /> <span>Reminder: {one.text}</span></p>)}
      </div>
    </>
  );
}
