import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { AskPanel } from "../components/study/AskPanel";
import { CardList } from "../components/study/CardList";
import { CreatePanel } from "../components/study/CreatePanel";
import { FlashCard } from "../components/study/FlashCard";
import { GuidePanel } from "../components/study/GuidePanel";
import { QuizPanel } from "../components/study/QuizPanel";
import { SignedOutContext } from "../components/study/signedOut";
import { SourcesPanel } from "../components/study/SourcesPanel";
import { WorkspaceShell } from "../components/WorkspaceShell";
import { useStudyAsk } from "../hooks/useStudyAsk";
import { useStudySession } from "../hooks/useStudySession";
import { useStudySources } from "../hooks/useStudySources";

const GRADE_KEYS = { "1": "again", "2": "good", "3": "easy" } as const;

type Tab = "ask" | "review" | "quiz" | "guide" | "cards";

// Study from your own documents: choose them, ask about them, and learn with flashcards. Answers and cards come
// from the notes; anything else is made only when asked for and is always labelled (see AskPanel).
export function StudyPage({ displayName, onLogout }: { displayName: string; onLogout: () => void }) {
  const sources = useStudySources(onLogout);
  const talk = useStudyAsk(onLogout);
  const session = useStudySession(onLogout);
  const [tab, setTab] = useState<Tab>("ask");
  const [opened, setOpened] = useState<Tab[]>([]); // a tab's part is made when it is first opened, and then stays
  const [version, setVersion] = useState(0); // goes up when cards were made, so the list is read again
  const { current, revealed, reveal, grade, reload } = session;
  const cardsMade = () => {
    setVersion((n) => n + 1);
    void reload();
  };
  const reviewing = tab === "review";

  // The key listener is added once and reads the newest state when a key is pressed. (A listener that is
  // re-added after every render has a short gap in which the page already shows the new card but the old
  // listener, which still believes no card is open, is the one attached: a quick key press was ignored.)
  // The layout effect runs inside the same commit that updates the screen, so the two never disagree.
  const latest = useRef({ current, reveal, grade, reviewing });
  useLayoutEffect(() => {
    latest.current = { current, reveal, grade, reviewing };
  });

  // Space or Enter turns the card; 1, 2, 3 grade. Only on the Review tab, not while typing, and not on a
  // button that the key would also press.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.ctrlKey || event.metaKey || event.altKey) return;
      const target = event.target instanceof HTMLElement ? event.target : null;
      if (target && ["INPUT", "SELECT", "TEXTAREA"].includes(target.tagName)) return;

      const now = latest.current;
      if (!now.current || !now.reviewing) return;

      if (event.key === " " || event.key === "Enter") {
        if (target && ["BUTTON", "A", "SUMMARY"].includes(target.tagName)) return;
        event.preventDefault();
        now.reveal();
      } else if (event.key in GRADE_KEYS) {
        void now.grade(GRADE_KEYS[event.key as keyof typeof GRADE_KEYS]);
      }
    };

    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const tabs: { id: Tab; label: string }[] = [
    { id: "ask", label: "Ask" },
    { id: "review", label: "Review" + (session.counts.due > 0 ? ` (${session.counts.due})` : "") },
    { id: "quiz", label: "Quiz" },
    { id: "guide", label: "Study guide" },
    { id: "cards", label: "All cards" },
  ];

  return (
    <WorkspaceShell current="study" title="Study" displayName={displayName} onLogout={onLogout}>
      <main className="library-page study-page">
        <div className="study-inner">
          <header className="study-head">
            <h1>Study</h1>
            <p>Choose your notes, ask questions about them, test yourself, and remember them with flashcards.</p>
          </header>

          <SignedOutContext value={onLogout}>
            <div className="study-grid">
              <SourcesPanel sources={sources} />

              <section className="study-main" aria-label="Study">
                <div className="study-tabs" role="tablist" aria-label="Ways to study">
                  {tabs.map((item) => (
                    <button
                      key={item.id}
                      type="button"
                      role="tab"
                      id={"study-tab-" + item.id}
                      aria-selected={tab === item.id}
                      aria-controls="study-tabpanel"
                      onClick={() => {
                        setTab(item.id);
                        setOpened((now) => (now.includes(item.id) ? now : [...now, item.id]));
                      }}
                    >
                      {item.label}
                    </button>
                  ))}
                </div>

                <div id="study-tabpanel" role="tabpanel" aria-labelledby={"study-tab-" + tab}>
                  {/* All but Review stay in the page when another tab is open: a form may hold typed text, and a
                      quiz or guide would be lost */}
                  <div hidden={tab !== "ask"}>
                    <AskPanel talk={talk} chosen={sources.chosen} onCardSaved={cardsMade} />
                  </div>

                  {tab === "review" && (
                    <>
                      {session.error && !session.loading && (
                        <p className="study-error" role="alert">
                          {session.error}
                        </p>
                      )}
                      {session.loading ? (
                        <p className="study-muted">Loading your cards…</p>
                      ) : current ? (
                        <FlashCard
                          key={current.id}
                          card={current}
                          position={session.position}
                          total={session.total}
                          revealed={revealed}
                          onReveal={reveal}
                          onGrade={(value) => void grade(value)}
                        />
                      ) : (
                        !session.error && (
                          <p className="study-empty">
                            {session.counts.total === 0
                              ? "No flashcards yet. Tick your notes under Sources and press Make flashcards."
                              : "Nothing to review right now. Each card comes back on the day you are likely to forget it."}
                          </p>
                        )
                      )}
                    </>
                  )}

                  {opened.includes("quiz") && (
                    <div hidden={tab !== "quiz"}>
                      <QuizPanel chosen={sources.chosen} onCardSaved={cardsMade} />
                    </div>
                  )}

                  {opened.includes("guide") && (
                    <div hidden={tab !== "guide"}>
                      <GuidePanel chosen={sources.chosen} />
                    </div>
                  )}

                  {opened.includes("cards") && (
                    <div hidden={tab !== "cards"}>
                      <CardList chosen={sources.chosen} version={version} onChanged={() => void reload()} />
                    </div>
                  )}
                </div>
              </section>

              <CreatePanel chosen={sources.chosen} counts={session.counts} onMade={cardsMade} onReview={() => setTab("review")} />
            </div>
          </SignedOutContext>
        </div>
      </main>
    </WorkspaceShell>
  );
}
