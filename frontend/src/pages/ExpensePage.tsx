import { useCallback, useEffect, useRef, useState } from "react";
import { ask } from "../services/confirm";
import { useSearchParams } from "react-router-dom";
import {
  UnauthorizedError,
  clearTrackerList,
  createTrackerList,
  deleteRecord,
  deleteTrackerList,
  getBudget,
  getRecordTotals,
  getRecordUnits,
  getRecords,
  getTrackerLists,
  renameTrackerList,
  saveRecord,
  setRecordDone,
} from "../api";
import type { BudgetCardData, ExpenseRecord, ExpenseTotal, TrackerList } from "../types";
import { BudgetSummary } from "../components/BudgetSummary";
import { ExpenseForm } from "../components/ExpenseForm";
import { ExpenseLists } from "../components/ExpenseLists";
import { ExpenseMonths } from "../components/ExpenseMonths";
import { ExpenseTotals } from "../components/ExpenseTotals";
import { KindForm } from "../components/KindForm";
import { KindOverview } from "../components/KindOverview";
import { StatCard } from "../components/StatCard";
import { WorkoutOverview } from "../components/WorkoutOverview";
import { useSpace } from "../hooks/useSpace";
import { PageHead } from "../components/PageHead";
import { WorkspaceShell } from "../components/WorkspaceShell";
import { addAmounts, monthlyTotals, monthsBack, type MonthTotal } from "../services/expenseMonths";
import { cleanCategory, formatAmount } from "../services/expenseText";
import { dateRange, localDate, readableDate, type DateFilter } from "../services/journalText";
import { describeWorkout, personalBests, trainingDays } from "../services/workoutStats";
import { burst } from "../services/sparks";

const SHOWN = 200; // the newest records listed; the totals always cover all of them
const ALL_FROM = "1970-01-01";
const ALL_TO = "9999-12-31";
const CATEGORY_DELAY_MS = 250;
const MONTH_RECORDS = 1000; // the most the server returns; the month breakdown counts these

const FILTERS: { id: DateFilter; label: string }[] = [
  { id: "all", label: "All" },
  { id: "week", label: "This week" },
  { id: "month", label: "This month" },
];

interface Listed { items: ExpenseRecord[]; total: number; matched: number }

const EXTRA_KINDS: TrackerList["kind"][] = ["habit", "total", "average", "reading"]; // lists with their own summary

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
  const [months, setMonths] = useState<{ rows: MonthTotal[]; capped: boolean } | null>(null);
  const [training, setTraining] = useState<{ items: ExpenseRecord[]; capped: boolean; since: string } | null>(null);
  const [overview, setOverview] = useState<{ items: ExpenseRecord[]; capped: boolean } | null>(null); // habit, measure and reading lists
  const [goals, setGoals] = useState<Record<string, number>>({});
  const [list, setList] = useState<Listed | null>(null);
  const [totals, setTotals] = useState<ExpenseTotal[] | null>(null);
  const [budget, setBudget] = useState<BudgetCardData | null>(null);
  const [units, setUnits] = useState<string[]>([]);
  const [editing, setEditing] = useState<ExpenseRecord | null>(null);
  const [formKey, setFormKey] = useState(0);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [tickError, setTickError] = useState("");
  const [moveError, setMoveError] = useState("");
  const [loadError, setLoadError] = useState("");
  const [notice, setNotice] = useState("");
  const [today] = useState(() => localDate(new Date()));
  const savingRef = useRef(false);
  const [params] = useSearchParams();
  // A link from the chat names its list; otherwise the one open last
  const [firstList] = useState(() => params.get("list") ?? readLastList());
  const linked = useRef(params.get("list")); // until that list has been found
  const wanted = useRef(0); // the latest range the user chose to see
  const budgetTurn = useRef(0); // the latest look at the budget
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
  const backwards = from !== "" && to !== "" && from > to;
  const range = custom ? { from: from || undefined, to: to || undefined } : dateRange(filter, new Date());
  const rangeFrom = range.from;
  const rangeTo = range.to;
  const rangeLabel = custom ? "your dates" : filter === "all" ? "all time" : filter === "week" ? "this week" : "this month";

  const shownLists = lists && inSpace(lists, active);
  const selected = shownLists?.find((item) => item.id === selectedId) ?? null;
  const kind = selected?.kind ?? null;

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
  }, [signedOut, firstList, active, setActive]);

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

  // Where the open list's budget stands: shown only for a spending list that has one. It is looked at
  // again after every load of the records (a tick, a save, a delete) and when the window gets focus,
  // since a budget can be set or changed in the chat.
  const loadBudget = useCallback(() => {
    const turn = ++budgetTurn.current;

    if (!selectedId || kind !== "spending") return; // a workout list has no budget

    getBudget(selectedId)
      .then((found) => {
        if (turn === budgetTurn.current) setBudget(found);
      })
      .catch((failure: unknown) => {
        // No budget on this list (not found) or a busy server: no summary, and the page works as before
        if (!signedOut(failure) && turn === budgetTurn.current) setBudget(null);
      });
  }, [selectedId, kind, signedOut]);

  const load = useCallback(() => {
    if (!selectedId) return;

    const turn = ++wanted.current;

    Promise.all([
      getRecords({ from: rangeFrom, to: rangeTo, category: category || undefined, limit: SHOWN, listId: selectedId }),
      getRecordTotals({ from: rangeFrom ?? ALL_FROM, to: rangeTo ?? ALL_TO, category: category || undefined, listId: selectedId }),
      // The month breakdown (money lists) and the training overview (workout lists) cover the
      // last twelve months, whatever the date filter is
      kind === "spending" || kind === "workout" || (kind !== null && EXTRA_KINDS.includes(kind))
        ? getRecords({ from: monthsBack(new Date(), 11), limit: MONTH_RECORDS, listId: selectedId })
        : Promise.resolve(null),
    ])
      .then(([records, sums, recent]) => {
        if (turn !== wanted.current) return;

        setList(records);
        setTotals(sums);
        setMonths(recent && kind === "spending" ? { rows: monthlyTotals(recent.items), capped: recent.matched > recent.items.length } : null);
        setTraining(
          recent && kind === "workout"
            ? { items: recent.items, capped: recent.matched > recent.items.length, since: monthsBack(new Date(), 11) }
            : null,
        );
        setOverview(
          recent && kind !== null && EXTRA_KINDS.includes(kind) ? { items: recent.items, capped: recent.matched > recent.items.length } : null,
        );
        setLoadError("");
        loadBudget();
      })
      .catch((failure: unknown) => {
        if (signedOut(failure) || turn !== wanted.current) return;
        setLoadError("Could not load your records. Please try again.");
      });
  }, [rangeFrom, rangeTo, category, selectedId, kind, signedOut, loadBudget]);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    window.addEventListener("focus", loadBudget);

    return () => window.removeEventListener("focus", loadBudget);
  }, [loadBudget]);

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
    setList(null);
    setTotals(null);
    setMonths(null);
    setOverview(null);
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

  const createList = async (name: string, newKind: TrackerList["kind"], checklist: boolean): Promise<string | null> => {
    try {
      const made = active
        ? await createTrackerList(name, newKind, checklist, active)
        : checklist ? await createTrackerList(name, newKind, true) : await createTrackerList(name, newKind);

      setLists((current) => [...(current ?? []), made]);
      choose(made.id);

      return null;
    } catch (failure) {
      if (signedOut(failure)) return null;

      return failure instanceof Error ? failure.message : "Could not create the list.";
    }
  };

  const renameList = async (name: string): Promise<string | null> => {
    if (!selected) return null;

    try {
      const renamed = await renameTrackerList(selected.id, name);

      setLists((current) => (current ?? []).map((item) => (item.id === renamed.id ? { ...item, name: renamed.name } : item)));

      return null;
    } catch (failure) {
      if (signedOut(failure)) return null;

      return failure instanceof Error ? failure.message : "Could not rename the list.";
    }
  };

  const removeList = async () => {
    if (!selected) return;
    if (!(await ask({ title: `Delete the list "${selected.name}" and all its records?`, text: "This cannot be undone.", action: "Delete", danger: true }))) return;

    setError("");
    setNotice("");

    try {
      await deleteTrackerList(selected.id);

      const rest = (lists ?? []).filter((item) => item.id !== selected.id);

      setLists(rest);
      choose(openFirst(inSpace(rest, active)));
      setNotice("List deleted.");
      loadLists(); // deleting the main list gives that role to another
    } catch (failure) {
      if (!signedOut(failure)) setError(failure instanceof Error ? failure.message : "Could not delete the list.");
    }
  };

  const clearList = async () => {
    if (!selected || selected.count === 0) return;

    const what = selected.count === 1 ? "the 1 record" : `all ${selected.count} records`;
    if (!(await ask({ title: `Delete ${what} in "${selected.name}"?`, text: "The list stays. This cannot be undone.", action: "Delete", danger: true }))) return;

    setError("");
    setNotice("");

    try {
      await clearTrackerList(selected.id);
      setEditing(null);
      setFormKey((key) => key + 1);
      setNotice("All records deleted.");
      load();
      loadLists();
    } catch (failure) {
      if (!signedOut(failure)) setError(failure instanceof Error ? failure.message : "Could not delete the records.");
    }
  };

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

  const headline = (totals ?? []).reduce<Map<string, string[]>>((sums, line) => {
    sums.set(line.unit, [...(sums.get(line.unit) ?? []), line.total]);
    return sums;
  }, new Map());

  // Highest single amount, within the unit used most: currencies are not compared
  const shownItems = list?.items ?? [];
  const unitUse = new Map<string, number>();
  for (const item of shownItems) unitUse.set(item.unit, (unitUse.get(item.unit) ?? 0) + 1);
  const mainUnit = [...unitUse.keys()].sort((a, b) => unitUse.get(b)! - unitUse.get(a)!)[0] ?? "";
  const highest = shownItems.filter((item) => item.unit === mainUnit)
    .reduce<ExpenseRecord | null>((best, item) => (!best || Number(item.amount) > Number(best.amount) ? item : best), null);
  const capped = !!list && list.matched > list.items.length;
  const categoryCount = totals ? new Set(totals.map((line) => line.category)).size : null;
  const bought = shownItems.filter((item) => item.done).length;
  const waiting = loadError ? "–" : "…";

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

          <section className="journal-card tracker-filters" aria-label="Filters">
            <div className="journal-card-head">
              <h2>Filters</h2>
              {(filter !== "all" || custom || categoryText !== "") && (
                <button type="button" className="doc-link"
                  onClick={() => { setFilter("all"); setFrom(""); setTo(""); setCategoryText(""); setCategory(""); }}>
                  Clear filters
                </button>
              )}
            </div>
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
                <input id="expense-from" type="date" value={from} max={to || undefined} aria-invalid={backwards} aria-describedby={backwards ? "expense-dates" : undefined} onChange={(event) => setFrom(event.target.value)} />
              </div>
              <div className="expense-field">
                <label htmlFor="expense-to">To</label>
                <input id="expense-to" type="date" value={to} min={from || undefined} aria-invalid={backwards} aria-describedby={backwards ? "expense-dates" : undefined} onChange={(event) => setTo(event.target.value)} />
              </div>
              <div className="expense-field">
                <label htmlFor="expense-filter-category">Filter by category</label>
                <input id="expense-filter-category" type="text" maxLength={40} autoComplete="off"
                  value={categoryText} onChange={(event) => setCategoryText(event.target.value)} />
              </div>
            </div>
            {backwards && <p className="expense-hint is-problem" id="expense-dates" role="alert">The From date is after the To date, so nothing can match.</p>}
          </section>

          {!extra && (
          <div className="tracker-stats">
            <StatCard title={workout ? "Workouts" : checklist ? "Total price" : "Total spending"}
              label={workout ? "Workouts logged" : "Total of this list"}
              hint={rangeLabel}>
              {workout ? (
                <strong>{list ? list.matched : waiting}</strong>
              ) : totals === null ? (
                <p className="journal-empty">{loadError ? "Not loaded." : "Loading…"}</p>
              ) : headline.size === 0 ? (
                <p className="journal-empty">Nothing recorded in this range.</p>
              ) : (
                <p className="expense-headline-numbers">
                  {[...headline.keys()].sort().map((unit) => (
                    <strong key={unit}>{formatAmount(addAmounts(headline.get(unit)!)) + (unit ? " " + unit : "")}</strong>
                  ))}
                </p>
              )}
            </StatCard>
            {workout ? (
              <>
                <StatCard title="Training days" hint="last 12 months">
                  <strong>{training ? trainingDays(training.items).size : waiting}</strong>
                </StatCard>
                <StatCard title="Exercises" hint={rangeLabel}>
                  <strong>{categoryCount ?? waiting}</strong>
                </StatCard>
                <StatCard title="Bests on record" hint="last 12 months">
                  <strong>{training ? personalBests(training.items).length : waiting}</strong>
                </StatCard>
              </>
            ) : (
              <>
                <StatCard title={checklist ? "Items" : "Total records"} hint={rangeLabel}>
                  <strong>{list ? list.matched : waiting}</strong>
                </StatCard>
                {checklist ? (
                  <>
                    <StatCard title="Ticked off" hint={capped ? "of the newest " + shownItems.length : "bought so far"}>
                      <strong>{list ? bought : waiting}</strong>
                    </StatCard>
                    <StatCard title="Still to buy" hint={capped ? "of the newest " + shownItems.length : "left on the list"}>
                      <strong>{list ? shownItems.length - bought : waiting}</strong>
                    </StatCard>
                  </>
                ) : (
                  <>
                    <StatCard title="Highest expense"
                      hint={highest ? highest.category + (capped ? " (newest " + shownItems.length + ")" : "") + (unitUse.size > 1 ? " · " + (mainUnit || "no unit") + " only" : "") : rangeLabel}>
                      <strong>{highest ? formatAmount(highest.amount) + (highest.unit ? " " + highest.unit : "") : list ? "–" : waiting}</strong>
                    </StatCard>
                    <StatCard title="Categories" hint={rangeLabel}>
                      <strong>{categoryCount ?? waiting}</strong>
                    </StatCard>
                  </>
                )}
              </>
            )}
          </div>
          )}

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
              <>
              <div className={"tracker-table-head" + (checklist ? " has-ticks" : "")} aria-hidden="true">
                {checklist && <span />}
                <span>Date</span><span>{workout ? "Exercise" : kind === "habit" ? "Habit" : kind === "reading" ? "Title" : "Category"}</span><span>{workout ? "Details" : simple ? "" : "Amount"}</span><span>Actions</span>
              </div>
              <ul className={"expense-list tracker-table" + (checklist ? " has-ticks" : "")}>
                {list.items.map((record) => (
                  <li key={record.id} className={checklist && record.done ? "is-done" : undefined}>
                    {checklist && (
                      <input type="checkbox" className="expense-tick" checked={!!record.done}
                        aria-label={`Mark ${record.category} as bought`} onChange={() => void tick(record)} />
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
                      <button type="button" onClick={() => edit(record)}>Edit</button>
                      <button type="button" onClick={() => void remove(record)}>Delete</button>
                    </div>
                  </li>
                ))}
              </ul>
              </>
            )}
            {list && list.matched > list.items.length && (
              <p className="journal-empty">Showing the newest {list.items.length} of {list.matched}. The totals cover all of them.</p>
            )}
          </section>
          </>
          )}
        </div>
      </main>
    </WorkspaceShell>
  );
}
