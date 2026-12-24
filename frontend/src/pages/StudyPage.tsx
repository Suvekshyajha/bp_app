import { useEffect, useLayoutEffect, useRef } from "react";
import { useStudySession } from "../hooks/useStudySession";
import { GeneratePanel } from "../components/study/GeneratePanel";
import { StudyCardView } from "../components/study/StudyCardView";
import { WorkspaceShell } from "../components/WorkspaceShell";

const GRADE_KEYS = { "1": "again", "2": "good", "3": "easy" } as const;

// Quiz yourself on your own documents. The questions are made once from the text (and checked against it);
// when each one comes back is worked out by the server from how you grade it.
export function StudyPage({ displayName, onLogout }: { displayName: string; onLogout: () => void }) {
  const session = useStudySession();
  const { current, revealed, reveal, grade, reload } = session;

  // The key listener is added once and reads the newest state when a key is pressed. (A listener that is
  // re-added after every render has a short gap in which the page already shows the new card but the old
  // listener, which still believes no card is open, is the one attached: a quick key press was ignored.)
  // The layout effect runs inside the same commit that updates the screen, so the two never disagree.
  const latest = useRef({ current, reveal, grade });
  useLayoutEffect(() => {
    latest.current = { current, reveal, grade };
  });

  // Space shows the answer; 1, 2, 3 grade. Not while typing, and not on a button that space would also press.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.ctrlKey || event.metaKey || event.altKey) return;
      const target = event.target instanceof HTMLElement ? event.target : null;
      if (target && ["INPUT", "SELECT", "TEXTAREA"].includes(target.tagName)) return;

      const now = latest.current;
      if (!now.current) return;

      if (event.key === " ") {
        if (target?.tagName === "BUTTON") return;
        event.preventDefault();
        now.reveal();
      } else if (event.key in GRADE_KEYS) {
        void now.grade(GRADE_KEYS[event.key as keyof typeof GRADE_KEYS]);
      }
    };

    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  return (
    <WorkspaceShell current="study" title="Study" displayName={displayName} onLogout={onLogout}>
      <main className="library-page journal-page study-page">
        <div className="journal-inner">
          <header className="journal-head">
            <div>
              <span className="journal-kicker">FROM YOUR OWN NOTES</span>
              <h1>Study</h1>
              <p>
                Questions made from your documents, each kept with the passage it came from. A card comes back sooner
                when you grade it Again and later when you grade it Easy.
              </p>
            </div>
            <dl className="study-counts" aria-label="Your cards">
              <div><dt>Due</dt><dd>{session.counts.due}</dd></div>
              <div><dt>New</dt><dd>{session.counts.new}</dd></div>
              <div><dt>Done today</dt><dd>{session.counts.reviewedToday}</dd></div>
            </dl>
          </header>

          {session.error && !session.loading && (
            <p className="study-error" role="alert">
              {session.error}
            </p>
          )}

          {session.loading ? (
            <p className="study-note">Loading your cards…</p>
          ) : current ? (
            <StudyCardView card={current} revealed={revealed} busy={false} onReveal={reveal} onGrade={(g) => void grade(g)} />
          ) : (
            !session.error && (
              <p className="study-note study-empty">
                {session.counts.total === 0
                  ? "No questions yet. Make some from a document below."
                  : "Nothing due right now. Come back later, or make more questions below."}
              </p>
            )
          )}

          <GeneratePanel onGenerated={() => void reload()} />
        </div>
      </main>
    </WorkspaceShell>
  );
}
