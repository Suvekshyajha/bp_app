import type { ExpenseRecord, TrackerList } from "../types";
import { formatAmount } from "../services/expenseText";
import { readableDate } from "../services/journalText";
import { describeWorkout } from "../services/workoutStats";

// The records of a list, newest first; a checklist can be ticked here
export function RecordTable({ records, kind, checklist, onTick, onEdit, onDelete }: {
  records: ExpenseRecord[];
  kind: TrackerList["kind"] | null;
  checklist: boolean;
  onTick: (record: ExpenseRecord) => void;
  onEdit: (record: ExpenseRecord) => void;
  onDelete: (record: ExpenseRecord) => void;
}) {
  const workout = kind === "workout";
  const simple = kind === "habit" || kind === "reading"; // no amount to show

  return (
    <>
    <div className={"tracker-table-head" + (checklist ? " has-ticks" : "")} aria-hidden="true">
      {checklist && <span />}
      <span>Date</span><span>{workout ? "Exercise" : kind === "habit" ? "Habit" : kind === "reading" ? "Title" : "Category"}</span><span>{workout ? "Details" : simple ? "" : "Amount"}</span><span>Actions</span>
    </div>
    <ul className={"expense-list tracker-table" + (checklist ? " has-ticks" : "")}>
      {records.map((record) => (
        <li key={record.id} className={checklist && record.done ? "is-done" : undefined}>
          {checklist && (
            <input type="checkbox" className="expense-tick" checked={!!record.done}
              aria-label={`Mark ${record.category} as bought`} onChange={() => onTick(record)} />
          )}
          <time dateTime={record.entryDate}>{readableDate(record.entryDate)}</time>
          <div className="expense-list-main">
            <span>{record.category}</span>
            <strong>
              {workout
                ? describeWorkout(record) || "no details"
                : kind === "habit"
                  ? "Done"
                  : kind === "reading"
                    ? "Finished"
                    : checklist && Number(record.amount) === 0
                  ? "no price yet"
                  : formatAmount(record.amount) + (record.unit ? " " + record.unit : "")}
            </strong>
          </div>
          <div className="expense-list-actions">
            <button type="button" onClick={() => onEdit(record)}>Edit</button>
            <button type="button" onClick={() => onDelete(record)}>Delete</button>
          </div>
        </li>
      ))}
    </ul>
    </>
  );
}
