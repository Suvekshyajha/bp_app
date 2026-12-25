import { useState, type FormEvent } from "react";
import type { TrackerList } from "../types";
import { PlusIcon } from "./Icons";
import { MoveToSpace } from "./MoveToSpace";

const MAX_NAME = 40;

const KIND_NAMES: Record<TrackerList["kind"], string> = {
  spending: "Spending list", workout: "Workout list", habit: "Habit list", total: "Measure that adds up",
  average: "Measure that averages", reading: "Reading list",
};

// The user's lists as tabs, a form to make a new one, and the open list's
// title with rename and delete. Every list can be renamed, emptied or deleted.
// Creating and renaming report back an error message (or null), so a failure
// keeps what was typed.
export function ExpenseLists({
  lists,
  selected,
  onSelect,
  onCreate,
  onRename,
  onDelete,
  onClear,
  onMoved,
  onMoveError,
}: {
  lists: TrackerList[];
  selected: TrackerList | null; // null: this space has no list yet
  onSelect: (id: string) => void;
  onCreate: (name: string, kind: TrackerList["kind"], checklist: boolean) => Promise<string | null>;
  onRename: (name: string) => Promise<string | null>;
  onDelete: () => void;
  onClear: () => void; // delete the records, keep the list
  onMoved: (id: string, spaceId: string | null) => void;
  onMoveError: (message: string) => void;
}) {
  const [name, setName] = useState("");
  const [kind, setKind] = useState<TrackerList["kind"]>("spending");
  const [checklist, setChecklist] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [newName, setNewName] = useState("");
  const [renameError, setRenameError] = useState("");
  const [creating, setCreating] = useState(false);
  const [menuId, setMenuId] = useState<string | null>(null); // the list whose actions menu is open

  // The rename form belongs to the list it was opened on, never to the next one
  const renaming = renamingId !== null && renamingId === selected?.id;
  if (renamingId !== null && !renaming) {
    setRenamingId(null);
    setRenameError("");
  }

  const create = async (event: FormEvent) => {
    event.preventDefault();
    const tidy = name.trim().replace(/\s+/g, " ");

    if (!tidy || busy) return;

    setBusy(true);
    setError("");
    const failed = await onCreate(tidy, kind, kind === "spending" && checklist);
    setBusy(false);

    if (failed) {
      setError(failed);
      return;
    }

    setName("");
    setChecklist(false);
    setCreating(false);
  };

  const rename = async (event: FormEvent) => {
    event.preventDefault();
    const tidy = newName.trim().replace(/\s+/g, " ");

    if (!tidy || busy) return;

    setBusy(true);
    setRenameError("");
    const failed = await onRename(tidy);
    setBusy(false);

    if (failed) setRenameError(failed);
    else setRenamingId(null);
  };

  const menuOpen = menuId !== null && menuId === selected?.id;

  return (
    <section className="expense-lists" aria-label="Your lists">
      <div className="tracker-lists-bar">
        <div className="expense-tabs" role="group" aria-label="Lists">
          {lists.map((item) => (
            <button key={item.id} type="button" title={item.name} aria-pressed={item.id === selected?.id} onClick={() => { setMenuId(null); onSelect(item.id); }}>
              {item.name} <span className="tracker-count">({item.count})</span>
            </button>
          ))}
        </div>
        <button type="button" className="tracker-new" aria-expanded={creating} onClick={() => { setCreating(!creating); setError(""); }}>
          <PlusIcon /> New list
        </button>
      </div>

      {creating && (
        <form className="expense-newlist" onSubmit={(event) => void create(event)}>
          <div className="expense-field">
            <label htmlFor="expense-newlist-name">New list name</label>
            <input id="expense-newlist-name" type="text" maxLength={MAX_NAME} autoComplete="off" placeholder="Groceries, Workouts…" autoFocus
              value={name} disabled={busy} onChange={(event) => setName(event.target.value)} />
          </div>
          <div className="expense-field">
            <label htmlFor="expense-newlist-kind">List type</label>
            <select id="expense-newlist-kind" value={kind} disabled={busy}
              onChange={(event) => setKind(event.target.value as TrackerList["kind"])}>
              <option value="spending">Spending (money, with totals)</option>
              <option value="workout">Workout (with streaks)</option>
              <option value="habit">Habit (daily, with streaks)</option>
              <option value="total">Measure that adds up (water, steps)</option>
              <option value="average">Measure that averages (sleep, mood)</option>
              <option value="reading">Reading (books finished)</option>
            </select>
          </div>
          <button type="submit" className="lib-upload" disabled={busy || name.trim() === ""}>Create list</button>
          {kind === "spending" && (
            <div className="expense-check">
              <input id="expense-newlist-checklist" type="checkbox" checked={checklist} disabled={busy}
                onChange={(event) => setChecklist(event.target.checked)} />
              <label htmlFor="expense-newlist-checklist">Checklist: tick items off as bought</label>
            </div>
          )}
          {error && <p className="memory-error" role="alert">{error}</p>}
        </form>
      )}

      {selected === null ? (
        <p className="journal-empty">No lists in this space yet. Make one with New list, or move one here from All spaces.</p>
      ) : (
      <div className="expense-list-head">
        {renaming ? (
          <form className="expense-rename" onSubmit={(event) => void rename(event)}>
            <div className="expense-field">
              <label htmlFor="expense-rename-name">List name</label>
              <input id="expense-rename-name" type="text" maxLength={MAX_NAME} autoComplete="off" autoFocus
                value={newName} disabled={busy} onChange={(event) => setNewName(event.target.value)} />
            </div>
            <button type="submit" className="lib-upload" disabled={busy || newName.trim() === ""}>Save name</button>
            <button type="button" className="expense-cancel" onClick={() => { setRenamingId(null); setRenameError(""); }}>Cancel</button>
            {renameError && <p className="memory-error" role="alert">{renameError}</p>}
          </form>
        ) : (
          <>
            <div>
              <h2>{selected.name}</h2>
              <span className="expense-kind">{KIND_NAMES[selected.kind]}</span>
            </div>
            <MoveToSpace kind="list" id={selected.id} name={selected.name} spaceId={selected.spaceId}
              onMoved={(spaceId) => onMoved(selected.id, spaceId)} onError={onMoveError} />
            <div className="tracker-menu"
              onKeyDown={(event) => { if (event.key === "Escape") setMenuId(null); }}
              onBlur={(event) => { if (!event.currentTarget.contains(event.relatedTarget)) setMenuId(null); }}>
              <button type="button" className="tracker-menu-button" aria-label="List actions" aria-expanded={menuOpen}
                onClick={() => setMenuId(menuOpen ? null : selected.id)}>⋯</button>
              {menuOpen && (
                <div className="tracker-menu-items">
                  <button type="button" onClick={() => { setMenuId(null); setNewName(selected.name); setRenamingId(selected.id); }}>Rename list</button>
                  <button type="button" className="is-danger" disabled={selected.count === 0} onClick={() => { setMenuId(null); onClear(); }}>Delete all records</button>
                  <button type="button" className="is-danger" onClick={() => { setMenuId(null); onDelete(); }}>Delete list</button>
                </div>
              )}
            </div>
          </>
        )}
      </div>
      )}
    </section>
  );
}
