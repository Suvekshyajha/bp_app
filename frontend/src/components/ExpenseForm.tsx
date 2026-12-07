import { useRef, useState, type FormEvent } from "react";
import type { ExpenseRecord } from "../types";
import { MAX_CATEGORY_CHARS, MAX_UNIT_CHARS, cleanCategory, cleanUnit, parseAmount } from "../services/expenseText";

const DAY = /^\d{4}-\d{2}-\d{2}$/;

// The form to add a record, or to change the one being edited. The unit is
// free text: the suggestions are only the units the user has used before.
// The record id is made once per form, so trying again after a failed save
// reuses it and cannot add a second record.
export function ExpenseForm({
  units,
  editing,
  today,
  saving,
  error,
  priceOptional = false,
  onSave,
  onCancel,
}: {
  units: string[];
  editing: ExpenseRecord | null;
  today: string;
  saving: boolean;
  error: string;
  priceOptional?: boolean; // a checklist item: the price may be left empty (saved as 0)
  onSave: (id: string, record: Omit<ExpenseRecord, "id">) => void;
  onCancel: () => void;
}) {
  const [amount, setAmount] = useState(priceOptional && editing?.amount === "0" ? "" : (editing?.amount ?? ""));
  const [unit, setUnit] = useState(editing?.unit ?? "");
  const [category, setCategory] = useState(editing?.category ?? "");
  const [day, setDay] = useState(editing?.entryDate ?? today);
  const id = useRef(editing?.id ?? crypto.randomUUID());

  const checked = priceOptional && amount.trim() === "" ? "0" : parseAmount(amount, priceOptional);
  const tidyCategory = cleanCategory(category);
  const valid = checked !== null && tidyCategory !== "" && DAY.test(day) && day <= today;

  const submit = (event: FormEvent) => {
    event.preventDefault();

    if (!valid || saving || checked === null) return;

    onSave(id.current, { amount: checked, unit: cleanUnit(unit), category: tidyCategory, entryDate: day });
  };

  return (
    <form className="expense-form" onSubmit={submit} aria-label={editing ? "Change record" : "Add a record"}>
      <div className="expense-field">
        <label htmlFor="expense-amount">{priceOptional ? "Price (optional)" : "Amount"}</label>
        <input id="expense-amount" name="expense-amount" type="text" inputMode="decimal" autoComplete="off"
          value={amount} aria-invalid={amount !== "" && checked === null} disabled={saving}
          onChange={(event) => setAmount(event.target.value)} />
      </div>
      <div className="expense-field">
        <label htmlFor="expense-unit">Unit</label>
        <input id="expense-unit" name="expense-unit" type="text" list="expense-units" autoComplete="off"
          placeholder="no unit" maxLength={MAX_UNIT_CHARS} value={unit} disabled={saving}
          onChange={(event) => setUnit(event.target.value)} />
        <datalist id="expense-units">
          {units.map((item) => <option key={item} value={item} />)}
        </datalist>
      </div>
      <div className="expense-field">
        <label htmlFor="expense-category">Category</label>
        <input id="expense-category" name="expense-category" type="text" autoComplete="off"
          maxLength={MAX_CATEGORY_CHARS} value={category} disabled={saving}
          onChange={(event) => setCategory(event.target.value)} />
      </div>
      <div className="expense-field">
        <label htmlFor="expense-date">Date</label>
        <input id="expense-date" name="expense-date" type="date" value={day} max={today} disabled={saving}
          onChange={(event) => setDay(event.target.value)} />
      </div>

      {amount !== "" && checked === null && (
        <p className="expense-hint">Enter an amount above 0 with up to 2 decimals.</p>
      )}
      {error && <p className="memory-error" role="alert">{error}</p>}

      <div className="expense-actions">
        <button type="submit" className="lib-upload" disabled={!valid || saving}>
          {editing ? "Save changes" : "Save"}
        </button>
        {editing && <button type="button" className="expense-cancel" disabled={saving} onClick={onCancel}>Cancel</button>}
      </div>
    </form>
  );
}
