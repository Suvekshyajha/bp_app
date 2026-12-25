import { useEffect, useState } from "react";
import { NotFoundError, getBudget, getJournalDays, getRecords, getTrackerLists } from "../api";
import { FAILED, useLoad, type Load } from "../hooks/useLoad";
import { onTrackerChange } from "../services/trackerChanges";
import { addDays, monthBounds, type Month } from "../services/journalStats";
import type { BudgetCardData, ExpenseRecord, JournalDay, TrackerList } from "../types";

export type { Load };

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
const SETTLE_MS = 300; // several changes in a row are read once
const WINDOW_DAYS = 90; // long enough to hold the month before the chosen one, and a fair run of mood days

// The 90 days ending on the last day of the month
export function windowFor(month: Month): { from: string; to: string } {
  const { to } = monthBounds(month);

  return { from: addDays(to, 1 - WINDOW_DAYS), to };
}

// Goes up when the Tracker changed in this browser, and when the user comes back to the page (the change may have been
// made on another device). A page nobody sees waits until it is looked at.
function useChanges(): number {
  const [changes, setChanges] = useState(0);

  useEffect(() => {
    let timer: number | undefined;

    const again = () => {
      if (document.hidden) return;

      window.clearTimeout(timer);
      timer = window.setTimeout(() => setChanges((count) => count + 1), SETTLE_MS);
    };
    const stop = onTrackerChange(again);

    window.addEventListener("focus", again);
    document.addEventListener("visibilitychange", again);

    return () => {
      stop();
      window.clearTimeout(timer);
      window.removeEventListener("focus", again);
      document.removeEventListener("visibilitychange", again);
    };
  }, []);

  return changes;
}

// Each source loads and fails on its own, so one failed request blanks one card only.
export function useInsightsData(month: Month, onLogout: () => void): InsightsData {
  const { from, to } = windowFor(month);
  const [attempt, setAttempt] = useState(0);
  const changes = useChanges();
  const window = `${attempt}:${from}:${to}`;

  const lists = useLoad("lists:" + attempt, () => getTrackerLists(), onLogout, changes);

  const records = useLoad(
    "records:" + window,
    async () => {
      const found = await getRecords({ from, to, limit: RECORD_LIMIT });

      return { items: found.items, capped: found.matched > found.items.length, from, to };
    },
    onLogout,
    changes,
  );

  const days = useLoad("days:" + window, () => getJournalDays(from, to), onLogout, changes);

  // A budget belongs to a spending list; one that has none answers "not found", which is not a failure
  const spendingIds = lists.status === "ready" ? lists.data.filter((entry) => entry.kind === "spending").map((entry) => entry.id) : null;

  const found = useLoad(
    spendingIds === null ? null : "budgets:" + attempt,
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
    `${changes}:${spendingIds?.join(",")}`,
  );

  return { lists, records, days, budgets: lists.status === "error" ? FAILED : found, retry: () => setAttempt((count) => count + 1) };
}
