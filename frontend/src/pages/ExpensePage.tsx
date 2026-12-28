import { useCallback, useEffect, useRef, useState } from "react";
import { ask } from "../services/confirm";
import { useSearchParams } from "react-router-dom";
import {
  UnauthorizedError,
  deleteRecord,
  getTrackerLists,
  saveRecord,
  setRecordDone,
} from "../api";
import type { ExpenseRecord, TrackerList } from "../types";
import { BudgetSummary } from "../components/BudgetSummary";
import { ExpenseForm } from "../components/ExpenseForm";
import { ExpenseLists } from "../components/ExpenseLists";
import { ExpenseMonths } from "../components/ExpenseMonths";
import { ExpenseTotals } from "../components/ExpenseTotals";
import { KindForm } from "../components/KindForm";
import { KindOverview } from "../components/KindOverview";
import { RecurringCard } from "../components/RecurringCard";
import { RemindersCard } from "../components/RemindersCard";
import { RecordTable } from "../components/RecordTable";
import { TrackerFigures } from "../components/TrackerFigures";
import { TrackerFilters } from "../components/TrackerFilters";
import { WorkoutOverview } from "../components/WorkoutOverview";
import { EXTRA_KINDS, useTrackerData } from "../hooks/useTrackerData";
import { useListActions } from "../hooks/useListActions";
import { useSpace } from "../hooks/useSpace";
import { PageHead } from "../components/PageHead";
import { WorkspaceShell } from "../components/WorkspaceShell";
import { monthsBack } from "../services/expenseMonths";
import { cleanCategory } from "../services/expenseText";
import { dateRange, localDate, type DateFilter } from "../services/journalText";
import { burst } from "../services/sparks";

const CATEGORY_DELAY_MS = 250;
const DEFAULT_GOAL = 3; // workout days wanted per week until the user picks another

// The weekly goal is a personal setting kept in the browser, per list
function readGoal(listId: string): number {
  try {
    const stored = Number(window.localStorage.getItem("workout-goal:" + listId));
    return Number.isInteger(stored) && stored >= 1 && stored <= 7 ? stored : DEFAULT_GOAL;
  } catch {
    return DEFAULT_GOAL;
  }
}

const LAST_LIST = "expense-list"; // the list open last, kept in the browser

function readLastList(): string | null {
  try {
    return window.localStorage.getItem(LAST_LIST);
  } catch {
    return null;
  }
}

// The lists of the active space (null = all), and the one to open: the wanted one, else the main one
const inSpace = (lists: TrackerList[], space: string | null) => (space ? lists.filter((item) => item.spaceId === space) : lists);
const openFirst = (lists: TrackerList[], wanted?: string | null) =>
  (lists.find((item) => item.id === wanted) ?? lists.find((item) => item.isDefault) ?? lists[0])?.id ?? null;

export function ExpensePage({ displayName, onLogout }: { displayName: string; onLogout: () => void }) {
  const { active, setActive } = useSpace();
  const [filter, setFilter] = useState<DateFilter>("all");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [categoryText, setCategoryText] = useState("");
  const [category, setCategory] = useState("");
  const [lists, setLists] = useState<TrackerList[] | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [goals, setGoals] = useState<Record<string, number>>({});
  const [editing, setEditing] = useState<ExpenseRecord | null>(null);
  const [formKey, setFormKey] = useState(0);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [tickError, setTickError] = useState("");
  const [moveError, setMoveError] = useState("");
  const [notice, setNotice] = useState("");
  const [today] = useState(() => localDate(new Date()));
  const savingRef = useRef(false);
  const [params] = useSearchParams();
  // A link from the chat names its list; otherwise the one open last
  const [firstList] = useState(() => params.get("list") ?? readLastList());
  const linked = useRef(params.get("list")); // until that list has been found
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

  const shownLists = lists && inSpace(lists, active);
  const selected = shownLists?.find((item) => item.id === selectedId) ?? null;
  const kind = selected?.kind ?? null;

  const { list, setList, totals, months, training, overview, budget, units, loadError, setLoadError, load, loadBudget, loadUnits, clearShown } =
    useTrackerData({ selectedId, kind, rangeFrom, rangeTo, category, signedOut });

  // The lists, and which one is open: the one that was open, or else the default
  const loadLists = useCallback(() => {
    getTrackerLists()
      .then((found) => {
        const target = found.find((item) => item.id === linked.current);
        linked.current = null;

        // A link names a list outside this space: show everything, so that it can open
        if (target && active && target.spaceId !== active) {
          setActive(null);
          setLists(found);
          setSelectedId(target.id);
          return;
        }

        setLists(found);
        setSelectedId((current) => openFirst(inSpace(found, active), current ?? firstList));
      })
      .catch((failure: unknown) => {
        if (!signedOut(failure)) setLoadError("Could not load your lists. Please try again.");
      });
  }, [signedOut, firstList, active, setActive, setLoadError]);

  useEffect(() => {
    if (!selectedId) return;

    try {
      window.localStorage.setItem(LAST_LIST, selectedId);
    } catch {
      // a browser that will not keep it opens the default list next time
    }
  }, [selectedId]);

  useEffect(() => {
    loadLists();
  }, [loadLists]);

  useEffect(() => {
    const timer = window.setTimeout(() => setCategory(cleanCategory(categoryText)), CATEGORY_DELAY_MS);
    return () => window.clearTimeout(timer);
  }, [categoryText]);

  // The form is far above the record list: bring it to the user
  useEffect(() => {
    if (!editing) return;

    const input = document.getElementById("expense-amount");
    input?.focus({ preventScroll: true });
    input?.scrollIntoView?.({ block: "center" });
  }, [editing]);

  const save = async (id: string, record: Omit<ExpenseRecord, "id">) => {
    if (savingRef.current) return;

    savingRef.current = true;
    setSaving(true);
    setError("");
    setNotice("");

    try {
      await saveRecord(id, { ...record, listId: editing?.listId ?? selectedId ?? undefined });
      setEditing(null);
      setFormKey((key) => key + 1);
      setNotice(editing ? "Changes saved." : "Record saved.");
      load();
      loadUnits();
      loadLists(); // the tab counts
    } catch (failure) {
      if (!signedOut(failure)) setError(failure instanceof Error ? failure.message : "Could not save the record.");
    } finally {
      savingRef.current = false;
      setSaving(false);
    }
  };

  // "Done today" on a habit: the same save as the form, under a new id
  const markDone = async (habit: string) => {
    if (savingRef.current || !selectedId) return;

    savingRef.current = true;
    setError("");
    setNotice("");

    try {
      await saveRecord(crypto.randomUUID(), { amount: "1", unit: "", category: habit, entryDate: today, listId: selectedId });
      setNotice(`${habit} done today.`);
      burst();
      load();
      loadLists();
    } catch (failure) {
      if (!signedOut(failure)) setError(failure instanceof Error ? failure.message : "Could not save the record.");
    } finally {
      savingRef.current = false;
    }
  };

  const remove = async (record: ExpenseRecord) => {
    if (!(await ask({ title: "Delete this record?", text: "This cannot be undone.", action: "Delete", danger: true }))) return;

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
      loadLists();
    } catch (failure) {
      if (!signedOut(failure)) setError(failure instanceof Error ? failure.message : "Could not delete the record.");
    }
  };

  const choose = (id: string | null) => {
    if (id === selectedId) return;

    setSelectedId(id);
    // The filters were for the list being left
    setFilter("all");
    setFrom("");
    setTo("");
    setCategoryText("");
    setCategory("");
    clearShown();
    setEditing(null);
    setFormKey((key) => key + 1);
    setError("");
    setTickError("");
    setNotice("");
  };

  // Another space: open one of its lists
  const [shownSpace, setShownSpace] = useState(active);
  if (shownSpace !== active) {
    setShownSpace(active);
    if (lists) choose(openFirst(inSpace(lists, active), selectedId));
  }

  const listMoved = (id: string, spaceId: string | null) => {
    const next = (lists ?? []).map((item) => (item.id === id ? { ...item, spaceId } : item));

    setMoveError("");
    setLists(next);
    choose(openFirst(inSpace(next, active), selectedId));
  };

  const { createList, renameList, removeList, clearList } = useListActions({
    active, lists, setLists, selected, choose, openFirst: (rest) => openFirst(inSpace(rest, active)), signedOut, setError, setNotice,
    reloadLists: loadLists,
    onCleared: () => { setEditing(null); setFormKey((key) => key + 1); load(); },
  });

  // Tick an item off or back on: shown at once, put back if the server refuses
  const tick = async (record: ExpenseRecord) => {
    const done = !record.done;
    const show = (value: boolean) =>
      setList((current) => current && {
        ...current,
        items: current.items.map((item) => (item.id === record.id ? { ...item, done: value } : item)),
      });

    setTickError("");
    show(done);

    try {
      await setRecordDone(record.id, done);
      if (done) burst();
      loadBudget();
    } catch (failure) {
      show(!done);
      if (!signedOut(failure)) setTickError(failure instanceof Error ? failure.message : "Could not update the item.");
    }
  };

  const retry = () => {
    setLoadError("");
    loadLists();
    load();
  };

  const checklist = selected?.checklist ?? false;
  const workout = kind === "workout";
  const extra = kind !== null && EXTRA_KINDS.includes(kind);
  const simple = kind === "habit" || kind === "reading"; // saved as an amount of 1: a name and a day are all that is asked
  const goal = selectedId ? (goals[selectedId] ?? readGoal(selectedId)) : DEFAULT_GOAL;

  const chooseGoal = (days: number) => {
    if (!selectedId) return;

    try {
      window.localStorage.setItem("workout-goal:" + selectedId, String(days));
    } catch {
      // a browser that will not keep it still shows the goal for this visit
    }
    setGoals((current) => ({ ...current, [selectedId]: days }));
  };

  const edit = (record: ExpenseRecord) => {
    setEditing(record);
    setFormKey((key) => key + 1);
    setError("");
    setNotice("");
  };

  return (
    <WorkspaceShell current="expenses" title="Tracker" displayName={displayName} onLogout={onLogout}>
      <main className="library-page journal-page tracker-page">
        <div className="journal-inner">
          <PageHead title="Tracker" text="Manage your spending, shopping, workouts and everyday lists." />

          {shownLists !== null && (selected !== null || active !== null) && (
            <ExpenseLists
              lists={shownLists}
              selected={selected}
              onSelect={choose}
              onCreate={createList}
              onRename={renameList}
              onDelete={() => void removeList()}
              onClear={() => void clearList()}
              onMoved={listMoved}
              onMoveError={setMoveError}
            />
          )}
          {moveError && <p className="memory-error" role="alert">{moveError}</p>}

          {/* A space with no list has no records to show or add */}
          {!(shownLists !== null && selected === null && active !== null) && (
          <>

          <TrackerFilters
            filter={filter} from={from} to={to} categoryText={categoryText}
            onFilter={(next) => { setFilter(next); setFrom(""); setTo(""); }} onFrom={setFrom} onTo={setTo} onCategory={setCategoryText}
            onClear={() => { setFilter("all"); setFrom(""); setTo(""); setCategoryText(""); setCategory(""); }}
          />

          {!extra && (
            <TrackerFigures
              kind={kind} checklist={checklist} list={list} totals={totals} training={training?.items ?? null}
              rangeLabel={rangeLabel} failed={loadError !== ""}
            />
          )}

          <section className="journal-card" aria-label={editing ? "Change record" : "Add a record"}>
            <div className="journal-card-head"><h2>{editing ? "Change record" : "Add a record"}</h2></div>
            {simple ? (
              <KindForm
                key={formKey}
                kind={kind as "habit" | "reading"}
                editing={editing}
                today={today}
                saving={saving}
                error={error}
                suggestions={kind === "habit" ? [...new Set((overview?.items ?? []).map((item) => item.category))] : []}
                onSave={save}
                onCancel={() => { setEditing(null); setFormKey((key) => key + 1); setError(""); }}
              />
            ) : (
            <ExpenseForm
              key={formKey}
              units={units}
              editing={editing}
              today={today}
              saving={saving}
              error={error}
              priceOptional={checklist}
              workout={workout}
              onSave={save}
              onCancel={() => { setEditing(null); setFormKey((key) => key + 1); setError(""); }}
            />
            )}
            {notice && <p className="journal-restore" role="status">{notice}</p>}
          </section>

          {budget !== null && kind === "spending" && budget.list_id === selectedId && <BudgetSummary card={budget} />}

          {extra && kind && !(loadError && !overview) && (
            <KindOverview
              kind={kind as "habit" | "total" | "average" | "reading"}
              records={overview?.items ?? null}
              capped={overview?.capped ?? false}
              today={today}
              onMarkDone={(habit) => void markDone(habit)}
            />
          )}

          {!workout && !extra && (
            <div className="tracker-analytics">
              {kind === "spending" && !(loadError && !months) && <ExpenseMonths months={months?.rows ?? null} capped={months?.capped ?? false} />}
              {!(loadError && !totals) && <ExpenseTotals totals={totals} label={rangeLabel} />}
            </div>
          )}

          {workout && !(loadError && !training) && (
            <WorkoutOverview
              records={training?.items ?? null}
              capped={training?.capped ?? false}
              today={today}
              since={training?.since ?? monthsBack(new Date(), 11)}
              goal={goal}
              onGoal={chooseGoal}
              onPickDay={(day) => {
                setFrom(day);
                setTo(day);
                document.getElementById("expense-records")?.scrollIntoView?.({ block: "start" });
              }}
            />
          )}

          <section id="expense-records" className="journal-card" aria-label="Records">
            <div className="journal-card-head">
              <h2>{workout ? "Workout history" : checklist ? "Shopping list" : extra ? "History" : "Transaction history"}</h2>
              {list && <span>{list.matched === 1 ? "1 record" : list.matched + " records"}</span>}
            </div>
            {loadError && (
              <p className="memory-error" role="status">
                {loadError} <button type="button" className="doc-link" onClick={retry}>Try again</button>
              </p>
            )}
            {tickError && <p className="memory-error" role="alert">{tickError}</p>}
            {checklist && list && list.items.length > 0 && (
              <p className="expense-bought">Bought {list.items.filter((item) => item.done).length} of {list.items.length}</p>
            )}
            {list === null ? (
              !loadError && <p className="journal-empty">Loading…</p>
            ) : list.items.length === 0 ? (
              <p className="journal-empty">
                {list.total === 0 ? "No records yet. Add your first one above." : "No records match these filters."}
              </p>
            ) : (
              <RecordTable records={list.items} kind={kind} checklist={checklist} onTick={(record) => void tick(record)} onEdit={edit} onDelete={(record) => void remove(record)} />
            )}
            {list && list.matched > list.items.length && (
              <p className="journal-empty">Showing the newest {list.items.length} of {list.matched}. The totals cover all of them.</p>
            )}
          </section>
          </>
          )}

          {kind === "spending" && selectedId && (
            <RecurringCard key={selectedId} listId={selectedId} units={units} onAdded={load} onLogout={onLogout} />
          )}

          <RemindersCard onLogout={onLogout} />
        </div>
      </main>
    </WorkspaceShell>
  );
}
