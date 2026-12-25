import { useCallback, useEffect, useRef, useState } from "react";
import { getBudget, getRecordTotals, getRecordUnits, getRecords } from "../api";
import type { BudgetCardData, ExpenseRecord, ExpenseTotal, TrackerList } from "../types";
import { monthlyTotals, monthsBack, type MonthTotal } from "../services/expenseMonths";

const SHOWN = 200; // the newest records listed; the totals always cover all of them
const ALL_FROM = "1970-01-01";
const ALL_TO = "9999-12-31";
const MONTH_RECORDS = 1000; // the most the server returns; the month breakdown counts these

interface Listed { items: ExpenseRecord[]; total: number; matched: number }

export const EXTRA_KINDS: TrackerList["kind"][] = ["habit", "total", "average", "reading"]; // lists with their own summary

// What the Tracker shows of the open list: its records and totals in the range, the summary of the last twelve
// months, its budget, and the units used so far
export function useTrackerData({ selectedId, kind, rangeFrom, rangeTo, category, signedOut }: {
  selectedId: string | null;
  kind: TrackerList["kind"] | null;
  rangeFrom?: string;
  rangeTo?: string;
  category: string;
  signedOut: (failure: unknown) => boolean;
}) {
  const [months, setMonths] = useState<{ rows: MonthTotal[]; capped: boolean } | null>(null);
  const [training, setTraining] = useState<{ items: ExpenseRecord[]; capped: boolean; since: string } | null>(null);
  const [overview, setOverview] = useState<{ items: ExpenseRecord[]; capped: boolean } | null>(null); // habit, measure and reading lists
  const [list, setList] = useState<Listed | null>(null);
  const [totals, setTotals] = useState<ExpenseTotal[] | null>(null);
  const [budget, setBudget] = useState<BudgetCardData | null>(null);
  const [units, setUnits] = useState<string[]>([]);
  const [loadError, setLoadError] = useState("");
  const wanted = useRef(0); // the latest range the user chose to see
  const budgetTurn = useRef(0); // the latest look at the budget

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

  // Another list: nothing of the one before may stay on screen
  const clearShown = () => {
    setList(null);
    setTotals(null);
    setMonths(null);
    setOverview(null);
  };

  return { list, setList, totals, months, training, overview, budget, units, loadError, setLoadError, load, loadBudget, loadUnits, clearShown };
}
