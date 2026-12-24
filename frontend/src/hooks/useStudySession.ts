import { useCallback, useEffect, useRef, useState } from "react";
import { NotFoundError, UnauthorizedError, getDueCards, reviewCard } from "../api";
import { localToday } from "../services/localDay";
import type { StudyCard, StudyCounts, StudyGrade } from "../types";

const BATCH = 20; // cards fetched at a time; more are fetched when these run out

const NO_COUNTS: StudyCounts = { total: 0, due: 0, new: 0, reviewedToday: 0 };

function messageOf(error: unknown): string {
  return error instanceof Error && error.message ? error.message : "Something went wrong. Please try again.";
}

// The cards due today, one at a time. The answer stays hidden until reveal(); a grade is sent to the server,
// which works out the next day (the browser never does), and only then does the next card appear.
export function useStudySession(onAuthError?: () => void) {
  const [cards, setCards] = useState<StudyCard[]>([]);
  const [counts, setCounts] = useState<StudyCounts>(NO_COUNTS);
  const [revealed, setRevealed] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [done, setDone] = useState(0); // graded since the page was opened, for "3 of 12"
  const sending = useRef(false);

  const show = useCallback((found: { cards: StudyCard[]; counts: StudyCounts }) => {
    setCards(found.cards);
    setCounts(found.counts);
    setRevealed(false);
    setError("");
    setLoading(false);
  }, []);

  const fail = useCallback(
    (e: unknown) => {
      if (e instanceof UnauthorizedError) onAuthError?.();
      setError(messageOf(e));
      setLoading(false);
    },
    [onAuthError],
  );

  const reload = useCallback(() => getDueCards(localToday(), BATCH).then(show, fail), [show, fail]);

  useEffect(() => {
    let live = true;
    getDueCards(localToday(), BATCH).then(
      (found) => live && show(found),
      (e) => live && fail(e),
    );

    return () => {
      live = false;
    };
  }, [show, fail]);

  const reveal = useCallback(() => setRevealed(true), []);

  const current = cards[0] ?? null;

  const grade = useCallback(
    async (value: StudyGrade) => {
      // Only a card whose answer has been seen is graded, and only one grade at a time
      if (!current || !revealed || sending.current) return;
      sending.current = true;

      try {
        await reviewCard(current.id, value, localToday());
        const rest = cards.slice(1);
        setCards(rest);
        setRevealed(false);
        setError("");
        setDone((n) => n + 1);
        setCounts((c) => ({ ...c, due: Math.max(c.due - 1, 0), reviewedToday: c.reviewedToday + 1 }));

        if (rest.length === 0) await reload(); // the batch is done: see whether more are due
      } catch (e) {
        if (e instanceof NotFoundError) await reload(); // deleted somewhere else: go on with what is left
        else fail(e); // the card stays, with its answer, so the grade can be sent again
      } finally {
        sending.current = false;
      }
    },
    [cards, current, fail, reload, revealed],
  );

  return {
    current, remaining: cards.length, counts, revealed, reveal, grade, loading, error, reload,
    position: done + 1, total: done + Math.max(counts.due, cards.length),
  };
}
