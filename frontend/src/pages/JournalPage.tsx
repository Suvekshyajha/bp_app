import { useCallback, useEffect, useRef, useState } from "react";
import { ask, whenYes } from "../services/confirm";
import { UnauthorizedError, deleteJournalEntry, getJournal, getJournalDays, getJournalEntry, saveJournalEntry } from "../api";
import type { JournalDay, JournalList, JournalSummary } from "../types";
import { PlusIcon, SearchIcon } from "../components/Icons";
import { JournalMonth } from "../components/JournalMonth";
import { useSpace } from "../hooks/useSpace";
import { useJournalExport } from "../hooks/useJournalExport";
import { useJournalSummary } from "../hooks/useJournalSummary";
import { EntryEditor } from "../components/EntryEditor";
import { JournalFilters } from "../components/JournalFilters";
import { JournalSummaryPanel } from "../components/JournalSummaryPanel";
import { MoodFace } from "../components/MoodFace";
import { PageHead } from "../components/PageHead";
import { WorkspaceShell } from "../components/WorkspaceShell";
import { plainText } from "../services/richText";
import { dateRange, localDate, readableDate, type DateFilter } from "../services/journalText";
import { clearJournalDraft, loadJournalDraft, saveJournalDraft, type SavedDraft } from "../services/journalDraft";
import { addDays, monthBounds, monthOf, moodFor, type Month } from "../services/journalStats";
import { MAX_CONTENT, freshDraft, message, narrowedHere, withEntry, type Draft } from "../services/journalList";

const RECENT = 5;
const ALL = 1000; // the most entries a user can keep
const SEARCH_DELAY_MS = 150;
const AUTOSAVE_MS = 1500; // unsaved writing is kept on this device this long after the last key
const TOPIC_DELAY_MS = 500; // a topic search asks the AI service: wait for the whole word

const MODES: { id: "keyword" | "topic"; label: string }[] = [
  { id: "keyword", label: "Keyword" },
  { id: "topic", label: "Topic" },
];

export function JournalPage({ displayName, onLogout }: { displayName: string; onLogout: () => void }) {
  const { active } = useSpace();
  const inSpace = active ? { spaceId: active } : {}; // added to what is asked of the server
  const logoutRef = useRef(onLogout);

  useEffect(() => {
    logoutRef.current = onLogout;
  }, [onLogout]);

  const signedOut = useCallback((failure: unknown) => {
    if (!(failure instanceof UnauthorizedError)) return false;
    logoutRef.current();
    return true;
  }, []);

  const { summary, summarize, summarizePeriod, closeSummary, dropSummary } = useJournalSummary(active, signedOut);
  const { exporting, exportProblem, exportAll } = useJournalExport(active, signedOut);

  const [draft, setDraft] = useState(freshDraft);
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [sending, setSending] = useState<{ item: JournalSummary; isNew: boolean } | null>(null);
  const [saved, setSaved] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  // A draft left on this device by an earlier visit, offered until the user decides
  const [pending, setPending] = useState<SavedDraft | null>(loadJournalDraft);
  const [draftKept, setDraftKept] = useState(false);
  const [query, setQuery] = useState("");
  const [search, setSearch] = useState("");
  const [mode, setMode] = useState<"keyword" | "topic">("keyword");
  const [opening, setOpening] = useState(false);
  const [filter, setFilter] = useState<DateFilter>("all");
  const [showAll, setShowAll] = useState(false);
  const [latest, setLatest] = useState<JournalList | null>(null);
  // Answers already received, so going back to a search shows it at once
  const [results, setResults] = useState<Record<string, JournalList>>({});
  const [failedKey, setFailedKey] = useState<string | null>(null);
  const [version, setVersion] = useState(0); // raised to load the list again
  const [moodFilter, setMoodFilter] = useState(0);
  const [tagFilter, setTagFilter] = useState("");
  const [selectedDay, setSelectedDay] = useState<string | null>(null); // chosen on the calendar
  const [shownMonth, setShownMonth] = useState<Month>(() => monthOf(localDate(new Date())));
  const [monthResult, setMonthResult] = useState<{ view: string; days: JournalDay[]; failed: boolean } | null>(null);
  const [streakDays, setStreakDays] = useState<ReadonlySet<string> | null>(null);

  // Tags of older entries, fetched only when asked for
  const [olderTags, setOlderTags] = useState<string[]>([]);

  const keyFor = (words: string) => JSON.stringify([words, words ? mode : "", filter, showAll, moodFilter, tagFilter, selectedDay, active]);

  // Another space: nothing on screen may be left over from the one before
  const [shownSpace, setShownSpace] = useState(active);
  if (shownSpace !== active) {
    setShownSpace(active);
    setLatest(null);
    setResults({});
    setMonthResult(null);
    setStreakDays(null);
    setOlderTags([]);
    setTagFilter("");
    setSelectedDay(null);
    dropSummary();
  }

  const typed = query.trim();
  const wantedKey = keyFor(typed);
  const known = results[wantedKey];
  const listError = failedKey === wantedKey;
  const waiting = !known && !listError;
  const narrowing = (typed && mode === "keyword") || moodFilter || tagFilter || selectedDay;
  const fetched =
    known ?? (waiting && latest && narrowing ? narrowedHere(latest, mode === "keyword" ? typed : "", moodFilter, tagFilter, selectedDay) : latest);
  const most = showAll ? ALL : RECENT;
  // An entry being saved is listed at once, where the view would include it
  const range = selectedDay ? { from: selectedDay, to: selectedDay } : dateRange(filter, new Date());
  const fits =
    sending && !typed &&
    (!active || sending.item.spaceId === active) &&
    (!moodFilter || sending.item.mood === moodFilter) &&
    (!tagFilter || (sending.item.tags ?? []).includes(tagFilter)) &&
    (!range.from || sending.item.entryDate >= range.from) &&
    (!range.to || sending.item.entryDate <= range.to);
  const list = fetched && fits ? withEntry(fetched, sending.item, sending.isNew, most) : fetched;

  const titleRef = useRef<HTMLInputElement>(null);
  const searchRef = useRef<HTMLInputElement>(null);
  const wanted = useRef(0); // the latest thing the user chose to see
  useEffect(() => {
    const delay = mode === "topic" ? TOPIC_DELAY_MS : SEARCH_DELAY_MS;
    const timer = window.setTimeout(() => setSearch(query.trim()), delay);
    return () => window.clearTimeout(timer);
  }, [query, mode]);

  useEffect(() => {
    let current = true; // a slower, older answer must not replace a newer one
    const key = JSON.stringify([search, search ? mode : "", filter, showAll, moodFilter, tagFilter, selectedDay, active]);

    getJournal({
      query: search,
      ...(search ? { mode } : {}),
      ...(selectedDay ? { from: selectedDay, to: selectedDay } : dateRange(filter, new Date())),
      ...(moodFilter ? { mood: moodFilter } : {}),
      ...(tagFilter ? { tag: tagFilter } : {}),
      limit: showAll ? ALL : RECENT,
      ...(active ? { spaceId: active } : {}),
    })
      .then((found) => {
        if (!current) return;
        setLatest(found);
        setResults((before) => ({ ...before, [key]: found }));
        setFailedKey(null);
      })
      .catch((failure: unknown) => {
        if (current && !signedOut(failure)) setFailedKey(key);
      });

    return () => {
      current = false;
    };
  }, [search, mode, filter, showAll, moodFilter, tagFilter, selectedDay, active, version, signedOut]);

  // The days of the month on the calendar (dates and moods only, never text)
  const monthView = shownMonth.year + "-" + shownMonth.month + "-" + (active ?? "");

  useEffect(() => {
    let current = true;
    const { from, to } = monthBounds(shownMonth);

    (active ? getJournalDays(from, to, active) : getJournalDays(from, to))
      .then((days) => current && setMonthResult({ view: monthView, days, failed: false }))
      .catch((failure: unknown) => {
        if (current && !signedOut(failure)) setMonthResult({ view: monthView, days: [], failed: true });
      });

    return () => {
      current = false;
    };
  }, [shownMonth, monthView, version, active, signedOut]);

  // Every day with an entry in the past year, for the count of days in a row
  useEffect(() => {
    let current = true;
    const today = localDate(new Date());

    const since = addDays(today, -400);

    (active ? getJournalDays(since, today, active) : getJournalDays(since, today))
      .then((days) => current && setStreakDays(new Set(days.map((day) => day.date))))
      .catch((failure: unknown) => {
        signedOut(failure); // otherwise the count is simply not shown
      });

    return () => {
      current = false;
    };
  }, [version, active, signedOut]);

  // After a change to the journal every earlier answer is out of date
  const reload = () => {
    setResults({});
    setOlderTags([]);
    setFailedKey(null);
    setVersion((value) => value + 1);
  };

  const loadAllTags = () => {
    getJournal({ limit: ALL, ...inSpace })
      .then((found) => setOlderTags([...new Set(found.items.flatMap((item) => item.tags ?? []))]))
      .catch((failure: unknown) => {
        signedOut(failure); // the tags on screen stay as they are
      });
  };

  // Closing or reloading the tab would lose unsaved writing
  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  const hasText = Boolean(draft.title.trim() || draft.content.trim());
  const tooLong = draft.content.length > MAX_CONTENT;

  // The writing not yet saved, for the moment the page is hidden or closed
  const unsaved = useRef<Draft | null>(null);

  useEffect(() => {
    unsaved.current = dirty && hasText ? draft : null;
  }, [dirty, hasText, draft]);

  // Keep it on this device a moment after the last change. While an older
  // draft waits for an answer it is left alone, not written over.
  useEffect(() => {
    if (!dirty || !hasText || pending) return;
    const timer = window.setTimeout(() => setDraftKept(saveJournalDraft(draft)), AUTOSAVE_MS);
    return () => window.clearTimeout(timer);
  }, [draft, dirty, hasText, pending]);

  const pendingRef = useRef(pending);
  useEffect(() => {
    pendingRef.current = pending;
  }, [pending]);

  // Leaving the page before that moment passes must not lose the writing
  useEffect(() => {
    const keepNow = () => {
      if (unsaved.current && !pendingRef.current) saveJournalDraft(unsaved.current);
    };
    const hidden = () => {
      if (document.visibilityState === "hidden") keepNow();
    };
    window.addEventListener("pagehide", keepNow);
    document.addEventListener("visibilitychange", hidden);
    return () => {
      keepNow(); // Back and Forward leave without any of the events above
      window.removeEventListener("pagehide", keepNow);
      document.removeEventListener("visibilitychange", hidden);
    };
  }, []);

  // True at once when there is nothing to lose, else the answer to the question
  const mayDiscard = (): boolean | Promise<boolean> => {
    if (!dirty || !hasText) return true;

    return ask({ title: "Discard the writing you have not saved?", action: "Discard", danger: true }).then((yes) => {
      if (!yes) return false;

      unsaved.current = null; // a late flush must not bring it back
      if (!pending) clearJournalDraft();
      return true;
    });
  };

  const change = (part: Partial<Draft>) => {
    setDraft((before) => ({ ...before, ...part }));
    setDirty(true);
    setSaved(false);
    setDraftKept(false);
    setProblem(null);
  };

  const show = (next: Draft) => {
    wanted.current += 1; // an entry still loading must not replace this
    setOpening(false);
    setDraft(next);
    setDirty(false);
    setSaved(false);
    setDraftKept(false);
    setProblem(null);
    if (!pending) clearJournalDraft();
    titleRef.current?.focus();
    titleRef.current?.scrollIntoView?.({ block: "center" });
  };

  // Pressing the chosen kind again clears the search
  const chooseMode = (next: "keyword" | "topic") => {
    if (next !== mode) {
      setMode(next);
      return;
    }

    setQuery("");
    setSearch("");
    setShowAll(false);
    searchRef.current?.focus();
  };

  const putBack = (pending: SavedDraft) => {
    wanted.current += 1;
    setOpening(false);
    setDraft({
      id: pending.id, title: pending.title, content: pending.content,
      entryDate: pending.entryDate, stored: pending.stored,
      mood: pending.mood ?? 0, tags: pending.tags ?? [],
    });
    setDirty(true);
    setSaved(false);
    setProblem(null);
    setPending(null);
    titleRef.current?.focus();
  };

  const restoreDraft = () => {
    if (pending) whenYes(mayDiscard(), () => putBack(pending));
  };

  const dropPending = () => {
    clearJournalDraft();
    setPending(null);
  };

  const startNew = () => whenYes(mayDiscard(), () => show(freshDraft()));

  const openEntry = (item: JournalSummary) => {
    if (saving || item.id === draft.id) return;

    whenYes(mayDiscard(), () => void openNow(item));
  };

  const openNow = async (item: JournalSummary) => {
    // A recent entry came with its text: open it at once. Empty text beside a
    // preview means the text was not sent: opening that, then saving, would
    // wipe the entry, so it is fetched instead
    if (item.content || (item.content === "" && !item.preview)) {
      show({
        id: item.id, title: item.title, content: item.content ?? "", entryDate: item.entryDate, stored: true,
        mood: item.mood ?? 0, tags: item.tags ?? [], spaceId: item.spaceId,
      });
      return;
    }

    const turn = ++wanted.current;
    setOpening(true);
    setProblem(null);

    try {
      const entry = await getJournalEntry(item.id);
      if (turn === wanted.current) show({ ...entry, stored: true, mood: entry.mood ?? 0, tags: entry.tags ?? [] });
    } catch (failure) {
      if (!signedOut(failure) && turn === wanted.current) {
        setOpening(false);
        setProblem("Could not open that entry. Please try again.");
      }
    }
  };

  const save = async () => {
    if (!hasText || saving || tooLong) return;

    const sent = draft;
    setSaving(true);
    setProblem(null);
    const item = {
      id: sent.id, title: sent.title.trim(), entryDate: sent.entryDate,
      preview: plainText(sent.content), content: sent.content, mood: sent.mood || null, tags: sent.tags,
      spaceId: sent.stored ? sent.spaceId : active,
    };
    setSending({ item, isNew: !sent.stored });

    try {
      await saveJournalEntry(sent.id, {
        title: sent.title, content: sent.content, entryDate: sent.entryDate, mood: sent.mood, tags: sent.tags,
        ...(sent.stored ? {} : inSpace),
      });
      // Ready for the next entry; the saved one is in the list
      setDraft(freshDraft());
      setDirty(false);
      setSaved(true);
      setDraftKept(false);
      unsaved.current = null;
      if (!pending) clearJournalDraft();
      titleRef.current?.focus();
      // Kept in the list while it is fetched again
      const inView = (!range.from || item.entryDate >= range.from) && (!range.to || item.entryDate <= range.to);
      const here = !active || item.spaceId === active;
      if (latest && !typed && inView && here) setLatest(withEntry(latest, item, !sent.stored, most));
      reload();
    } catch (failure) {
      // The draft stays exactly as it was
      if (!signedOut(failure)) setProblem(message(failure, "The entry was not saved. Please try again."));
    } finally {
      setSending(null);
      setSaving(false);
    }
  };

  const remove = async () => {
    if (!(await ask({ title: "Delete this entry?", text: "This cannot be undone.", action: "Delete", danger: true }))) return;

    try {
      await deleteJournalEntry(draft.id);
      show(freshDraft());
      reload();
    } catch (failure) {
      if (!signedOut(failure)) setProblem("The entry was not deleted. Please try again.");
    }
  };

  const narrowed = Boolean(typed) || filter !== "all" || Boolean(moodFilter || tagFilter || selectedDay);
  const tagsSeen = [...new Set([...(list?.items ?? []).flatMap((item) => item.tags ?? []), ...olderTags, ...(tagFilter ? [tagFilter] : [])])];
  // After a save the month stays as it is until its new days are here
  const month = monthResult && monthResult.view === monthView ? monthResult : null;

  return (
    <WorkspaceShell current="journal" title="Journal" displayName={displayName} onLogout={onLogout} canLeave={mayDiscard}>
      <main className="library-page journal-page">
        <div className="journal-inner">
          <PageHead title="Journal" text="A place to capture thoughts and return to them later.">
            {/* An empty new entry is already open otherwise */}
            {(draft.stored || hasText || opening) && (
              <button type="button" className="lib-upload" onClick={startNew} disabled={saving}>
                <PlusIcon /> New entry
              </button>
            )}
          </PageHead>

          {pending && (
            <p className="journal-restore" role="status">
              <span>
                You have an unsaved {pending.stored ? "edit" : "entry"} from{" "}
                {new Date(pending.savedAt).toLocaleString(undefined, {
                  day: "numeric", month: "short", hour: "numeric", minute: "2-digit",
                })}.
              </span>
              <button type="button" className="doc-link" onClick={restoreDraft}>Restore</button>
              <button type="button" className="doc-link" onClick={dropPending}>Discard</button>
            </p>
          )}

          <div className="journal-body">
            <EntryEditor
              draft={draft} titleRef={titleRef} saving={saving} opening={opening} saved={saved} dirty={dirty} draftKept={draftKept}
              hasText={hasText} problem={problem} onChange={change} onSave={() => void save()} onDelete={() => void remove()}
              onSummarize={() => void summarize("“" + (draft.title.trim() || "Untitled") + "”", { entryId: draft.id })}
              onMoved={(spaceId) => {
                setDraft((before) => (before.id === draft.id ? { ...before, spaceId } : before));
                reload();
              }}
              onMoveError={setProblem}
            />

            <section className="journal-card" aria-labelledby="journal-recent-title">
              <div className="journal-card-head">
                <h2 id="journal-recent-title">Recent entries</h2>
                {list && <span>{list.total === 1 ? "1 entry" : list.total + " entries"}</span>}
              </div>
              <div className="lib-search-wrap">
                <SearchIcon />
                <input
                  ref={searchRef}
                  type="search"
                  name="journal-search"
                  className="lib-search"
                  aria-label={mode === "topic" ? "Search entries by topic" : "Search entries by keyword"}
                  placeholder={mode === "topic" ? "A topic, such as work or family" : "Words in a title or text"}
                  maxLength={100}
                  value={query}
                  onChange={(event) => setQuery(event.target.value)}
                  onKeyDown={(event) => {
                    if (event.key === "Enter") setSearch(query.trim());
                  }}
                />
              </div>
              <div className="journal-find">
              <div className="journal-filters" role="group" aria-label="Search by">
                <span aria-hidden="true">Search by</span>
                {MODES.map((item) => (
                  <button key={item.id} type="button" aria-pressed={mode === item.id} onClick={() => chooseMode(item.id)}>
                    {item.label}
                  </button>
                ))}
              </div>
              <JournalFilters
                filter={selectedDay ? null : filter} onFilter={(next) => { setFilter(next); setSelectedDay(null); }}
                mood={moodFilter} onMood={setMoodFilter} tag={tagFilter} onTag={setTagFilter} tags={tagsSeen}
                onAllTags={!!list && list.total > list.items.length && olderTags.length === 0 ? loadAllTags : undefined}
                moreTags={!!list && list.total > list.items.length}
              />
              </div>
              {selectedDay && (
                <p className="journal-active">
                  <span>Showing {readableDate(selectedDay)}</span>
                  <button type="button" className="doc-link" onClick={() => setSelectedDay(null)}>Show all</button>
                </p>
              )}

              <div className="journal-filters" role="group" aria-label="Summarize">
                <span className="is-short" aria-hidden="true">AI</span>
                <button type="button" disabled={!list || list.total === 0 || summary?.state === "loading"} onClick={() => summarizePeriod("week")}>Summarize this week</button>
                <button type="button" disabled={!list || list.total === 0 || summary?.state === "loading"} onClick={() => summarizePeriod("month")}>Summarize this month</button>
                {typed && (
                  <button type="button" disabled={summary?.state === "loading"} onClick={() => void summarize("About “" + typed + "”", { topic: typed })}>
                    About “{typed}”
                  </button>
                )}
              </div>

              {summary && <JournalSummaryPanel summary={summary} onClose={closeSummary} onOpen={openEntry} />}

              {listError && (
                <p className="doc-error" role="alert">
                  <span>
                    {mode === "topic" && search
                      ? "Topic search is not available right now. Try Keyword."
                      : "Could not load your entries."}
                  </span>
                  <button type="button" className="doc-link" onClick={reload}>Try again</button>
                </p>
              )}
              {!list && !listError && !typed && <p className="lib-loading">Loading…</p>}
              {waiting && typed && <p className="lib-loading" role="status">Searching…</p>}
              {!listError && !(waiting && typed) && list && list.items.length === 0 && (
                <p className="journal-empty">
                  {narrowed ? "No entries match." : active ? "No entries in this space yet." : "No entries yet. Write your first entry."}
                </p>
              )}
              {!listError && list && list.items.length > 0 && (
                <ul className="journal-list">
                  {list.items.map((item) => (
                    <li key={item.id}>
                      <button type="button" aria-current={item.id === draft.id ? "true" : undefined} onClick={() => void openEntry(item)}>
                        <strong>
                          {item.title || "Untitled"}
                          {moodFor(item.mood) && <span className="journal-item-mood" role="img" aria-label={"Mood " + moodFor(item.mood)?.label}><MoodFace value={moodFor(item.mood)!.value} /></span>}
                        </strong>
                        <time dateTime={item.entryDate}>{readableDate(item.entryDate)}</time>
                        <span>{sending?.item.id === item.id ? "Saving…" : item.preview}</span>
                        {!!item.tags?.length && <span className="journal-item-tags">{item.tags.map((tag) => "#" + tag).join(" ")}</span>}
                      </button>
                    </li>
                  ))}
                </ul>
              )}
              {!waiting && list && !showAll && list.matched > list.items.length && (
                <button type="button" className="doc-link" onClick={() => setShowAll(true)}>View all entries</button>
              )}
              {showAll && (
                <button type="button" className="doc-link" onClick={() => setShowAll(false)}>Show fewer</button>
              )}
              <div className="journal-export">
                <span role="status">
                  {exporting
                    ? exporting.total ? "Exporting " + exporting.done + " of " + exporting.total + "…" : "Exporting…"
                    : active ? "Download this space's entries" : "Download all your entries"}
                </span>
                <button type="button" className="doc-link" disabled={Boolean(exporting) || !list || list.total === 0} onClick={() => void exportAll("markdown")}>Markdown</button>
                <button type="button" className="doc-link" disabled={Boolean(exporting) || !list || list.total === 0} onClick={() => void exportAll("pdf")}>PDF</button>
              </div>
              {exportProblem && <p className="doc-error" role="alert"><span>{exportProblem}</span></p>}
            </section>
          </div>

          <JournalMonth
            shown={shownMonth}
            onShown={setShownMonth}
            today={localDate(new Date())}
            days={month?.days ?? []}
            status={!month ? "loading" : month.failed ? "error" : "ready"}
            streakDays={streakDays}
            selectedDay={selectedDay}
            onSelectDay={(day) => {
              setSelectedDay(day);
              if (day) {
                setFilter("all");
                setShowAll(false);
                // The filtered list is above the calendar
                document.getElementById("journal-recent-title")?.scrollIntoView?.({ block: "start" });
              }
            }}
          />
        </div>
      </main>
    </WorkspaceShell>
  );
}
