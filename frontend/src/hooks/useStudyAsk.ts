import { useCallback, useRef, useState } from "react";
import { UnauthorizedError, askNotes } from "../api";
import type { RetrievedMessage, StudyExtra } from "../types";

export type OutsideKind = Exclude<StudyExtra, "">;

export interface StudyTurn {
  id: number;
  rateId: string; // names this answer when it is rated; the server never learns what it said
  question: string;
  documentIds: string[]; // the documents it was asked about
  covered: boolean;
  answer: string;
  sources: RetrievedMessage[];
  // Text that is not from the notes, only when it was asked for. "" = nothing was found
  outside: Partial<Record<OutsideKind, { text: string; sources: RetrievedMessage[] }>>;
}

// What is running: a question that has no turn yet, or an outside part of a turn
export type StudyWait = { question: string } | { turnId: number; kind: OutsideKind } | null;

const MAX_EARLIER = 3;
const MAX_EARLIER_CHARS = 2000;

// Only answers from the notes are sent on. Web or AI text would reach the next notes answer, which could then
// repeat it as if it stood in the notes.
const earlierOf = (turns: StudyTurn[]) =>
  turns.slice(-MAX_EARLIER).map((turn) => ({ question: turn.question, answer: turn.answer.slice(0, MAX_EARLIER_CHARS) }));

// The talk on the Study page. It lives only as long as the page: an answer worth keeping becomes a flashcard.
// One request at a time; a question that failed goes back to the box, so nothing typed is lost.
export function useStudyAsk(onAuthError?: () => void) {
  const [turns, setTurns] = useState<StudyTurn[]>([]);
  const [draft, setDraft] = useState("");
  const [waiting, setWaiting] = useState<StudyWait>(null);
  const [error, setError] = useState("");
  const busy = useRef(false);
  const nextId = useRef(1);

  const run = useCallback(
    async (wait: NonNullable<StudyWait>, work: () => Promise<void>, failed?: () => void) => {
      if (busy.current) return;
      busy.current = true;
      setWaiting(wait);
      setError("");

      try {
        await work();
      } catch (e) {
        failed?.();
        if (e instanceof UnauthorizedError) onAuthError?.();
        else setError(e instanceof Error && e.message ? e.message : "Something went wrong. Please try again.");
      } finally {
        busy.current = false;
        setWaiting(null);
      }
    },
    [onAuthError],
  );

  const ask = useCallback(
    (documentIds: string[], extra: StudyExtra) => {
      const question = draft.trim();
      if (!question || documentIds.length === 0) return Promise.resolve();

      return run(
        { question },
        async () => {
          setDraft("");
          const found = await askNotes({ question, documentIds, extra, earlier: earlierOf(turns) });
          setTurns((current) => [
            ...current,
            {
              id: nextId.current++, rateId: crypto.randomUUID(), question, documentIds,
              covered: found.covered, answer: found.answer, sources: found.sources,
              outside: found.extraKind ? { [found.extraKind]: { text: found.extra, sources: found.extraSources } } : {},
            },
          ]);
        },
        () => setDraft((now) => (now ? question + "\n" + now : question)),
      );
    },
    [draft, run, turns],
  );

  // A part from outside the notes, for a question that was already asked
  const addOutside = useCallback(
    (turnId: number, kind: OutsideKind) => {
      const place = turns.findIndex((turn) => turn.id === turnId);
      if (place < 0) return Promise.resolve();
      const turn = turns[place];
      // The answer so far is sent too, so the new part adds to it
      const earlier = earlierOf(turns.slice(0, turn.answer ? place + 1 : place));

      return run({ turnId, kind }, async () => {
        const found = await askNotes({
          question: turn.question, documentIds: turn.documentIds, extra: kind, onlyExtra: true, earlier,
        });
        setTurns((current) =>
          current.map((t) =>
            t.id === turnId ? { ...t, outside: { ...t.outside, [kind]: { text: found.extra, sources: found.extraSources } } } : t,
          ),
        );
      });
    },
    [run, turns],
  );

  return { turns, draft, setDraft, waiting, error, ask, addOutside };
}

export type StudyTalk = ReturnType<typeof useStudyAsk>;
