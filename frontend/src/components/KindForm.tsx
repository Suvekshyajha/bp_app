import { useRef, useState, type FormEvent } from "react";
import type { ExpenseRecord } from "../types";
import { MAX_CATEGORY_CHARS, cleanCategory } from "../services/expenseText";

const DAY = /^\d{4}-\d{2}-\d{2}$/;

// The form for a habit ("meditate", done on a day) or a finished book (its title). Both are saved as an amount of 1:
// a habit with no unit, a book with the unit "book". The record id is made once per form, so trying again after a
// failed save reuses it and cannot add a second record.
export function KindForm({
  kind, editing, today, saving, error, suggestions, onSave, onCancel,
}: {
  kind: "habit" | "reading";
  editing: ExpenseRecord | null;
  today: string;
  saving: boolean;
  error: string;
  suggestions: string[];
  onSave: (id: string, record: Omit<ExpenseRecord, "id">) => void;
  onCancel: () => void;
}) {
  const [name, setName] = useState(editing?.category ?? "");
  const [day, setDay] = useState(editing?.entryDate ?? today);
  const [problem, setProblem] = useState("");
  const id = useRef(editing?.id ?? crypto.randomUUID());

  const label = kind === "habit" ? "Habit" : "Title";
  const dayLabel = kind === "habit" ? "Day" : "Finished on";

  const submit = (event: FormEvent) => {
    event.preventDefault();

    const category = cleanCategory(name);

    if (!category) return setProblem(kind === "habit" ? "Type the habit first." : "Type the title first.");
    if (!DAY.test(day) || day > today) return setProblem("Choose a day that is not in the future.");

    setProblem("");
    onSave(id.current, { amount: "1", unit: kind === "reading" ? "book" : "", category, entryDate: day });
  };

  const shown = problem || error;

  return (
    <form className="expense-form" onSubmit={submit} noValidate>
      <div className="expense-field">
        <label htmlFor="kind-name">{label}</label>
        <input id="kind-name" type="text" maxLength={MAX_CATEGORY_CHARS} autoComplete="off" list="kind-suggestions"
          value={name} onChange={(event) => setName(event.target.value)} />
        <datalist id="kind-suggestions">{suggestions.map((item) => <option key={item} value={item} />)}</datalist>
      </div>
      <div className="expense-field">
        <label htmlFor="kind-day">{dayLabel}</label>
        <input id="kind-day" type="date" max={today} value={day} onChange={(event) => setDay(event.target.value)} />
      </div>
      <button type="submit" className="lib-upload" disabled={saving}>{saving ? "Saving…" : editing ? "Save changes" : "Add"}</button>
      {editing && <button type="button" className="expense-cancel" onClick={onCancel}>Cancel</button>}
      {shown && <p className="memory-error" role="alert">{shown}</p>}
    </form>
  );
}
