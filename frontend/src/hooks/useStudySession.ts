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
// Only one topic is reviewed while `topic` is set.
export function useStudySession(onAuthError?: () => void) {
  const [cards, setCards] = useState<StudyCard[]>([]);
  const [counts, setCounts] = useState<StudyCounts>(NO_COUNTS);
  const [revealed, setRevealed] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [done, setDone] = useState(0); // graded since the page was opened, for "3 of 12"
  const [topic, setTopic] = useState<{ name: string; due: number } | null>(null);
  const sending = useRef(false);
  const only = useRef<string | undefined>(undefined); // the topic being reviewed
  const asked = useRef(0); // the newest request: an answer to an older one is dropped

  const waiting = useRef(false); // whether the newest request has no answer yet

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

  const load = useCallback(
    (name?: string) => {
      const mine = ++asked.current;
      waiting.current = true;
      const newest = () => {
        if (mine !== asked.current) return false;
        waiting.current = false;
        return true;
      };

      return (name === undefined ? getDueCards(localToday(), BATCH) : getDueCards(localToday(), BATCH, name)).then(
        (found) => (newest() ? show(found) : undefined),
        (e) => (newest() ? fail(e) : undefined),
      );
    },
    [show, fail],
  );
  const reload = useCallback(() => load(only.current), [load]);

  useEffect(() => {
    void load();

    return () => {
      asked.current += 1;
    };
  }, [load]);

  // Reviews the due cards of one topic, or with null of all of them again
  const choose = useCallback(
    (next: { name: string; due: number } | null) => {
      setTopic(next);
      only.current = next?.name;
      setCards([]);
      setDone(0);
      setRevealed(false);
      setLoading(true);
      void load(next?.name);
    },
    [load],
  );

  const reveal = useCallback(() => setRevealed(true), []);

  const current = cards[0] ?? null;

  const grade = useCallback(
    async (value: StudyGrade) => {
      // Only a card whose answer has been seen is graded, and only one grade at a time
      if (!current || !revealed || sending.current) return;
      sending.current = true;
      const before = asked.current;
      const reviewing = only.current;

      try {
        await reviewCard(current.id, value, localToday());
        if (before !== asked.current) {
          await reload(); // another topic was chosen, or cards were made, while the grade was on its way
          return;
        }
        const rest = cards.slice(1);
        setCards(rest);
        setRevealed(false);
        setError("");
        setDone((n) => n + 1);
        setCounts((c) => ({ ...c, due: Math.max(c.due - 1, 0), reviewedToday: c.reviewedToday + 1 }));

        // The batch is done: see whether more are due. Or an answer from before the grade is on its way, which
        // would bring this card back: ask again instead
        if (rest.length === 0 || waiting.current) await reload();
      } catch (e) {
        if (e instanceof NotFoundError) await reload(); // deleted somewhere else: go on with what is left
        else if (reviewing === only.current || e instanceof UnauthorizedError) fail(e); // the card stays, with its answer, so the grade can be sent again
      } finally {
        sending.current = false;
      }
    },
    [cards, current, fail, reload, revealed],
  );

  return {
    current, remaining: cards.length, counts, revealed, reveal, grade, loading, error, reload, topic, choose,
    position: done + 1, total: done + Math.max(topic ? topic.due - done : counts.due, cards.length),
  };
}
