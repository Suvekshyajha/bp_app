import { useEffect, useRef, useState } from "react";
import { summarizeJournal } from "../api";
import type { JournalSummaryResult } from "../types";
import { message } from "../services/journalList";
import { dateRange } from "../services/journalText";

export type ShownSummary = { label: string; state: "loading" | "done" | "error"; result?: JournalSummaryResult; problem?: string };

// A summary of entries written by the model: asked for, shown, closed. Of a space only its own entries are read.
export function useJournalSummary(active: string | null, signedOut: (failure: unknown) => boolean) {
  const inSpace = active ? { spaceId: active } : {};
  // The summary shown in its own panel: it is never put in a chat
  const [summary, setSummary] = useState<
    { label: string; state: "loading" | "done" | "error"; result?: JournalSummaryResult; problem?: string } | null
  >(null);
  const summaryTurn = useRef(0); // the latest summary asked for

  useEffect(() => {
    summaryTurn.current += 1; // a summary still being written was for the other space
  }, [active]);

  const summarize = async (label: string, scope: Parameters<typeof summarizeJournal>[0]) => {
    const turn = ++summaryTurn.current;
    setSummary({ label, state: "loading" });

    try {
      const result = await summarizeJournal(scope.entryId ? scope : { ...scope, ...inSpace });
      if (turn === summaryTurn.current) setSummary({ label, state: "done", result });
    } catch (failure) {
      if (turn !== summaryTurn.current || signedOut(failure)) return;
      setSummary({ label, state: "error", problem: message(failure, "The summary could not be written. Please try again.") });
    }
  };

  const summarizePeriod = (period: "week" | "month") =>
    void summarize(period === "week" ? "This week" : "This month", dateRange(period, new Date()));

  const closeSummary = () => {
    summaryTurn.current += 1; // an answer still on its way is no longer wanted
    setSummary(null);
  };

  // Another space: called while rendering, so it only empties the panel
  const dropSummary = () => setSummary(null);

  return { summary, summarize, summarizePeriod, closeSummary, dropSummary };
}
