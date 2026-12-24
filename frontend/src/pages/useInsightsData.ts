import { useEffect, useRef, useState } from "react";
import { NotFoundError, UnauthorizedError, getBudget, getJournalDays, getRecords, getTrackerLists } from "../api";
import { addDays, monthBounds, type Month } from "../services/journalStats";
import type { BudgetCardData, ExpenseRecord, JournalDay, TrackerList } from "../types";

export type Load<T> = { status: "loading" } | { status: "error" } | { status: "ready"; data: T };

export interface RecordsWindow {
  items: ExpenseRecord[];
  capped: boolean; // the server had more records than it returned: only the newest were read
  from: string;
  to: string;
}

export interface InsightsData {
  lists: Load<TrackerList[]>;
  records: Load<RecordsWindow>; // the 90 days ending on the last day of the month
  days: Load<JournalDay[]>; // the same 90 days
  budgets: Load<BudgetCardData[]>; // one per spending list that has a budget
  retry: () => void; // read everything once more, after a failure
}

const RECORD_LIMIT = 1000; // the most the server returns
const WINDOW_DAYS = 90; // long enough to hold the month before the chosen one, and a fair run of mood days

// The 90 days ending on the last day of the month
export function windowFor(month: Month): { from: string; to: string } {
  const { to } = monthBounds(month);

  return { from: addDays(to, 1 - WINDOW_DAYS), to };
}

const LOADING: Load<never> = { status: "loading" };
const FAILED: Load<never> = { status: "error" };

// Runs `load` again whenever `key` changes (a null key waits). An answer for an older key is dropped, so a slow
// reply for the month before can never replace the month shown now.
function useLoad<T>(key: string | null, load: () => Promise<T>, onLogout: () => void): Load<T> {
  const [state, setState] = useState<{ key: string | null; result: Load<T> }>({ key: null, result: LOADING });
  const latest = useRef({ load, onLogout });

  useEffect(() => {
    latest.current = { load, onLogout };
  });

  useEffect(() => {
    if (key === null) return;

    let current = true;

    latest.current.load().then(
      (data) => {
        if (current) setState({ key, result: { status: "ready", data } });
      },
      (failure: unknown) => {
        if (!current) return;
        if (failure instanceof UnauthorizedError) latest.current.onLogout();
        setState({ key, result: FAILED });
      },
    );

    return () => {
      current = false;
    };
  }, [key]);

  return state.key === key && key !== null ? state.result : LOADING;
}

// Each source loads and fails on its own, so one failed request blanks one card only.
export function useInsightsData(month: Month, onLogout: () => void): InsightsData {
  const { from, to } = windowFor(month);
  const [attempt, setAttempt] = useState(0);
  const window = `${attempt}:${from}:${to}`;

  const lists = useLoad("lists:" + attempt, () => getTrackerLists(), onLogout);

  const records = useLoad(
    "records:" + window,
    async () => {
      const found = await getRecords({ from, to, limit: RECORD_LIMIT });

      return { items: found.items, capped: found.matched > found.items.length, from, to };
    },
    onLogout,
  );

  const days = useLoad("days:" + window, () => getJournalDays(from, to), onLogout);

  // A budget belongs to a spending list; one that has none answers "not found", which is not a failure
  const spendingIds = lists.status === "ready" ? lists.data.filter((entry) => entry.kind === "spending").map((entry) => entry.id) : null;

  const found = useLoad(
    spendingIds === null ? null : `budgets:${attempt}:` + spendingIds.join(","),
    async () => {
      const cards = await Promise.all(
        (spendingIds ?? []).map(async (id) => {
          try {
            return await getBudget(id);
          } catch (failure) {
            if (failure instanceof NotFoundError) return null;
            throw failure;
          }
        }),
      );

      return cards.filter((card): card is BudgetCardData => card !== null);
    },
    onLogout,
  );

  return { lists, records, days, budgets: lists.status === "error" ? FAILED : found, retry: () => setAttempt((count) => count + 1) };
}
