import { useRef, useState, type FormEvent } from "react";
import type { ExpenseRecord } from "../types";
import { currencyOptions } from "../services/currencies";
import { MAX_CATEGORY_CHARS, MAX_UNIT_CHARS, cleanCategory, cleanUnit, parseAmount } from "../services/expenseText";

const CURRENCIES = currencyOptions();
const CURRENCY_CODES = new Set(CURRENCIES.map((item) => item.value));
const OTHER = "other"; // the dropdown choice that opens a box for any other unit

const DAY = /^\d{4}-\d{2}-\d{2}$/;
const WEIGHT = /^\d{1,4}(\.\d{1,2})?$/;
const MAX_WEIGHT_UNIT_CHARS = 10;

// A whole number in a range, or null when the text is not one. Empty is "not given" (0).
function whole(text: string, high: number): number | null {
  const tidy = text.trim();

  if (tidy === "") return 0;

  const value = Number(tidy);

  return /^\d{1,5}$/.test(tidy) && value >= 1 && value <= high ? value : null;
}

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
  workout = false,
  onSave,
  onCancel,
}: {
  units: string[];
  editing: ExpenseRecord | null;
  today: string;
  saving: boolean;
  error: string;
  priceOptional?: boolean; // a checklist item: the price may be left empty (saved as 0)
  workout?: boolean; // a workout list: sets, reps, weight and minutes, and the amount is an optional distance
  onSave: (id: string, record: Omit<ExpenseRecord, "id">) => void;
  onCancel: () => void;
}) {
  const [amount, setAmount] = useState((priceOptional || workout) && editing?.amount === "0" ? "" : (editing?.amount ?? ""));
  const [unit, setUnit] = useState(editing?.unit ?? "");
  const [category, setCategory] = useState(editing?.category ?? "");
  const [otherUnit, setOtherUnit] = useState(false);
  const [day, setDay] = useState(editing?.entryDate ?? today);
  const [sets, setSets] = useState(editing?.sets ? String(editing.sets) : "");
  const [reps, setReps] = useState(editing?.reps ? String(editing.reps) : "");
  const [weight, setWeight] = useState(editing?.weight ?? "");
  const [weightUnit, setWeightUnit] = useState(editing?.weightUnit ?? "");
  const [minutes, setMinutes] = useState(editing?.minutes ? String(editing.minutes) : "");
  const id = useRef(editing?.id ?? crypto.randomUUID());

  // Units used before (or on the record being changed) that are not currencies
  const ownUnits = [...new Set([...units, editing?.unit ?? ""])].filter((item) => item && !CURRENCY_CODES.has(item));

  const optionalAmount = priceOptional || workout;
  const checked = optionalAmount && amount.trim() === "" ? "0" : parseAmount(amount, optionalAmount);
  const tidyCategory = cleanCategory(category);

  // Workout details: empty means not given; anything else must be in range
  const setsNumber = whole(sets, 999);
  const repsNumber = whole(reps, 9999);
  const minutesNumber = whole(minutes, 1440);
  const weightText = weight.trim();
  const weightOk = weightText === "" || (WEIGHT.test(weightText) && Number(weightText) > 0);
  const detailsOk = !workout || (setsNumber !== null && repsNumber !== null && minutesNumber !== null && weightOk);
  const hasDetail = !!setsNumber || !!repsNumber || !!minutesNumber || weightText !== "";
  const hasAmount = checked !== null && Number(checked) > 0;
  const something = !workout || hasAmount || hasDetail; // a workout needs a distance or at least one detail

  const badAmount = amount !== "" && checked === null;
  const valid = checked !== null && detailsOk && something && tidyCategory !== "" && DAY.test(day) && day <= today;

  const submit = (event: FormEvent) => {
    event.preventDefault();

    if (!valid || saving || checked === null) return;

    onSave(id.current, {
      amount: checked,
      unit: workout && !hasAmount ? "" : cleanUnit(unit),
      category: tidyCategory,
      entryDate: day,
      ...(workout && setsNumber ? { sets: setsNumber } : {}),
      ...(workout && repsNumber ? { reps: repsNumber } : {}),
      ...(workout && weightText ? { weight: weightText, ...(weightUnit.trim() ? { weightUnit: weightUnit.trim().slice(0, MAX_WEIGHT_UNIT_CHARS) } : {}) } : {}),
      ...(workout && minutesNumber ? { minutes: minutesNumber } : {}),
    });
  };

  return (
    <form className="expense-form" onSubmit={submit} aria-label={editing ? "Change record" : "Add a record"}>
      <div className="expense-field">
        <label htmlFor="expense-amount">{workout ? "Distance (optional)" : priceOptional ? "Price (optional)" : "Amount"}</label>
        <input id="expense-amount" name="expense-amount" type="text" inputMode="decimal" autoComplete="off"
          value={amount} aria-invalid={badAmount} aria-describedby={badAmount ? "expense-amount-hint" : undefined} disabled={saving}
          onChange={(event) => setAmount(event.target.value)} />
      </div>
      <div className="expense-field">
        <label htmlFor="expense-unit">Unit</label>
        {workout ? (
          <>
            <input id="expense-unit" name="expense-unit" type="text" list="expense-units" autoComplete="off"
              placeholder="no unit" maxLength={MAX_UNIT_CHARS} value={unit} disabled={saving}
              onChange={(event) => setUnit(event.target.value)} />
            <datalist id="expense-units">
              {units.map((item) => <option key={item} value={item} />)}
            </datalist>
          </>
        ) : (
          <>
            <select id="expense-unit" name="expense-unit" value={otherUnit ? OTHER : unit} disabled={saving}
              onChange={(event) => {
                const chosen = event.target.value;
                setOtherUnit(chosen === OTHER);
                setUnit(chosen === OTHER ? "" : chosen);
              }}>
              <option value="">No unit</option>
              {ownUnits.length > 0 && (
                <optgroup label="Your units">
                  {ownUnits.map((item) => <option key={item} value={item}>{item}</option>)}
                </optgroup>
              )}
              <optgroup label="Currencies">
                {CURRENCIES.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}
              </optgroup>
              <option value={OTHER}>Other…</option>
            </select>
            {otherUnit && (
              <input type="text" aria-label="Other unit" name="expense-other-unit" autoComplete="off" autoFocus
                maxLength={MAX_UNIT_CHARS} value={unit} disabled={saving}
                onChange={(event) => setUnit(event.target.value)} />
            )}
          </>
        )}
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

      {workout && (
        <>
          <div className="expense-field">
            <label htmlFor="workout-sets">Sets</label>
            <input id="workout-sets" name="workout-sets" type="text" inputMode="numeric" autoComplete="off"
              value={sets} aria-invalid={setsNumber === null} aria-describedby={setsNumber === null ? "workout-hint" : undefined} disabled={saving} onChange={(event) => setSets(event.target.value)} />
          </div>
          <div className="expense-field">
            <label htmlFor="workout-reps">Reps</label>
            <input id="workout-reps" name="workout-reps" type="text" inputMode="numeric" autoComplete="off"
              value={reps} aria-invalid={repsNumber === null} aria-describedby={repsNumber === null ? "workout-hint" : undefined} disabled={saving} onChange={(event) => setReps(event.target.value)} />
          </div>
          <div className="expense-field">
            <label htmlFor="workout-weight">Weight</label>
            <input id="workout-weight" name="workout-weight" type="text" inputMode="decimal" autoComplete="off"
              value={weight} aria-invalid={!weightOk} aria-describedby={!weightOk ? "workout-hint" : undefined} disabled={saving} onChange={(event) => setWeight(event.target.value)} />
          </div>
          <div className="expense-field">
            <label htmlFor="workout-weight-unit">Weight unit</label>
            <input id="workout-weight-unit" name="workout-weight-unit" type="text" autoComplete="off" placeholder="kg"
              maxLength={MAX_WEIGHT_UNIT_CHARS} value={weightUnit} disabled={saving} onChange={(event) => setWeightUnit(event.target.value)} />
          </div>
          <div className="expense-field">
            <label htmlFor="workout-minutes">Minutes</label>
            <input id="workout-minutes" name="workout-minutes" type="text" inputMode="numeric" autoComplete="off"
              value={minutes} aria-invalid={minutesNumber === null} aria-describedby={minutesNumber === null ? "workout-hint" : undefined} disabled={saving} onChange={(event) => setMinutes(event.target.value)} />
          </div>
          {!detailsOk && (
            <p className="expense-hint is-problem" id="workout-hint" role="alert">Sets, reps and minutes are whole numbers, and weight has up to 2 decimals.</p>
          )}
        </>
      )}

      {badAmount && (
        <p className="expense-hint is-problem" id="expense-amount-hint" role="alert">{workout ? "Enter a distance with up to 2 decimals." : "Enter an amount above 0 with up to 2 decimals."}</p>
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
