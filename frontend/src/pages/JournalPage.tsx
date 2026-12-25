import { useCallback, useEffect, useRef, useState } from "react";
import { ask, whenYes } from "../services/confirm";
import { UnauthorizedError, deleteJournalEntry, getJournal, getJournalDays, getJournalEntry, saveJournalEntry, summarizeJournal } from "../api";
import type { JournalDay, JournalList, JournalSummary, JournalSummaryResult } from "../types";
import { PlusIcon, SearchIcon } from "../components/Icons";
import { JournalMonth } from "../components/JournalMonth";
import { MoodPicker } from "../components/MoodPicker";
import { RichEditor } from "../components/RichEditor";
import { TagInput } from "../components/TagInput";
import { MoveToSpace } from "../components/MoveToSpace";
import { useSpace } from "../hooks/useSpace";
import { SummaryText } from "../components/SummaryText";
import { PageHead } from "../components/PageHead";
import { WorkspaceShell } from "../components/WorkspaceShell";
import { plainText } from "../services/richText";
import { countWords, dateRange, localDate, readableDate, type DateFilter } from "../services/journalText";
import { clearJournalDraft, loadJournalDraft, saveJournalDraft, type SavedDraft } from "../services/journalDraft";
import { MOODS, addDays, monthBounds, monthOf, moodFor, type Month } from "../services/journalStats";
import {
  canDrawInPdf, downloadPdf, downloadText, fetchAllEntries, printHtml, toMarkdown, toPdf, toPrintHtml,
} from "../services/journalExport";

const RECENT = 5;
const MAX_CONTENT = 10000;
const ALL = 1000; // the most entries a user can keep
const SEARCH_DELAY_MS = 150;
const AUTOSAVE_MS = 1500; // unsaved writing is kept on this device this long after the last key
const TOPIC_DELAY_MS = 500; // a topic search asks the AI service: wait for the whole word

const MODES: { id: "keyword" | "topic"; label: string }[] = [
  { id: "keyword", label: "Keyword" },
  { id: "topic", label: "Topic" },
];

const FILTERS: { id: DateFilter; label: string }[] = [
  { id: "all", label: "All" },
  { id: "week", label: "This week" },
  { id: "month", label: "This month" },
];

// While the server answers: what is already on screen that fits the new search
function narrowedHere(list: JournalList, query: string, mood: number, tag: string, day: string | null): JournalList {
  const words = query ? query.toLowerCase().split(/\s+/) : [];
  const items = list.items.filter((item) => {
    const text = (item.title + " " + (item.content ?? item.preview)).toLowerCase();
    return (
      words.every((word) => text.includes(word)) &&
      (!mood || item.mood === mood) &&
      (!tag || (item.tags ?? []).includes(tag)) &&
      (!day || item.entryDate === day)
    );
  });
  return { ...list, items, matched: items.length };
}

// The list with this entry in its place, newest date first
function withEntry(list: JournalList, entry: JournalSummary, isNew: boolean, most: number): JournalList {
  const items = [entry, ...list.items.filter((item) => item.id !== entry.id)]
    .sort((a, b) => b.entryDate.localeCompare(a.entryDate))
    .slice(0, most);
  const added = isNew ? 1 : 0;
  return { items, total: list.total + added, matched: list.matched + added };
}

interface Draft {
  id: string;
  title: string;
  content: string;
  entryDate: string;
  stored: boolean; // the server has this entry
  mood: number; // 1 to 5, 0 = none given
  tags: string[];
  spaceId?: string | null; // of an entry the server has
}

const freshDraft = (): Draft => ({
  id: crypto.randomUUID(), title: "", content: "", entryDate: localDate(new Date()), stored: false, mood: 0, tags: [],
});

// The server explains itself in words; a bare status code is not for the user
const message = (failure: unknown, fallback: string) =>
  failure instanceof Error && !failure.message.startsWith("HTTP ") ? failure.message : fallback;

export function JournalPage({ displayName, onLogout }: { displayName: string; onLogout: () => void }) {
  const { active } = useSpace();
  const inSpace = active ? { spaceId: active } : {}; // added to what is asked of the server
  const [draft, setDraft] = useState(freshDraft);
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [sending, setSending] = useState<{ item: JournalSummary; isNew: boolean } | null>(null);
  const [saved, setSaved] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  // A draft left on this device by an earlier visit, offered until the user decides
  const [pending, setPending] = useState<SavedDraft | null>(loadJournalDraft);
  const [draftKept, setDraftKept] = useState(false);
  const [exporting, setExporting] = useState<{ done: number; total: number } | null>(null);
  const [exportProblem, setExportProblem] = useState<string | null>(null);
  // The summary shown in its own panel: it is never put in a chat
  const [summary, setSummary] = useState<
    { label: string; state: "loading" | "done" | "error"; result?: JournalSummaryResult; problem?: string } | null
  >(null);
  const summaryTurn = useRef(0); // the latest summary asked for
  const summaryRef = useRef<HTMLElement>(null);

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
  const [monthResult, setMonthResult] = useState<{ key: string; days: JournalDay[]; failed: boolean } | null>(null);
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
    setSummary(null);
  }

  useEffect(() => {
    summaryTurn.current += 1; // a summary still being written was for the other space
  }, [active]);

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
  const logoutRef = useRef(onLogout);

  useEffect(() => {
    logoutRef.current = onLogout;
  }, [onLogout]);

  const signedOut = useCallback((failure: unknown) => {
    if (!(failure instanceof UnauthorizedError)) return false;
    logoutRef.current();
    return true;
  }, []);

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
  const monthKey = shownMonth.year + "-" + shownMonth.month + "-" + version + "-" + (active ?? "");

  useEffect(() => {
    let current = true;
    const { from, to } = monthBounds(shownMonth);

    (active ? getJournalDays(from, to, active) : getJournalDays(from, to))
      .then((days) => current && setMonthResult({ key: monthKey, days, failed: false }))
      .catch((failure: unknown) => {
        if (current && !signedOut(failure)) setMonthResult({ key: monthKey, days: [], failed: true });
      });

    return () => {
      current = false;
    };
  }, [shownMonth, monthKey, active, signedOut]);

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
  const words = countWords(plainText(draft.content));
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

  const exportAll = async (kind: "markdown" | "pdf") => {
    if (exporting) return;

    setExporting({ done: 0, total: 0 });
    setExportProblem(null);

    try {
      const entries = await fetchAllEntries((done, total) => setExporting({ done, total }), active);
      const today = localDate(new Date());

      if (kind === "markdown") downloadText("journal-" + today + ".md", toMarkdown(entries, readableDate(today)));
      else if (canDrawInPdf(entries)) downloadPdf("journal-" + today + ".pdf", await toPdf(entries, readableDate(today)));
      else {
        // A PDF file cannot draw every script (Nepali, emoji): the browser prints those instead
        printHtml(toPrintHtml(entries, readableDate(today)));
        setExportProblem("Some entries use letters a PDF file cannot show, so the print window opened. Choose Save as PDF there.");
      }
    } catch (failure) {
      if (!signedOut(failure)) setExportProblem("The export did not finish. Please try again.");
    } finally {
      setExporting(null);
    }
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
  const filtersOn = [filter !== "all" && !selectedDay, moodFilter, tagFilter].filter(Boolean).length;
  const tagsSeen = [...new Set([...(list?.items ?? []).flatMap((item) => item.tags ?? []), ...olderTags, ...(tagFilter ? [tagFilter] : [])])];
  const month = monthResult && monthResult.key === monthKey ? monthResult : null;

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
            <form
              className="journal-card"
              aria-labelledby="journal-editor-title"
              onSubmit={(event) => {
                event.preventDefault();
                void save();
              }}
            >
              <div className="journal-card-head">
                <h2 id="journal-editor-title">{draft.stored ? "Edit journal entry" : "New journal entry"}</h2>
                <time dateTime={draft.entryDate}>{readableDate(draft.entryDate)}</time>
              </div>
              <input
                ref={titleRef}
                name="journal-title"
                className="journal-title"
                aria-label="Entry title"
                placeholder="Give this entry a title…"
                maxLength={200}
                value={draft.title}
                disabled={saving || opening}
                onChange={(event) => change({ title: event.target.value })}
              />
              <RichEditor
                key={draft.id}
                value={draft.content}
                disabled={saving || opening}
                label="Entry text"
                placeholder="What would you like to remember? Start wherever you are…"
                onChange={(content) => change({ content })}
                footer={<span>{tooLong ? "Too long to save: please shorten it" : words === 1 ? "1 word" : words + " words"}</span>}
              />
              <div className="journal-meta">
                <div className="journal-meta-row">
                  <span>Mood</span>
                  <MoodPicker value={draft.mood} disabled={saving || opening} onChange={(mood) => change({ mood })} />
                </div>
                <div className="journal-meta-row">
                  <span>Tags</span>
                  <TagInput value={draft.tags} disabled={saving || opening} onChange={(tags) => change({ tags })} />
                </div>
              </div>
              {problem && <p className="doc-error" role="alert"><span>{problem}</span></p>}
              <div className="journal-foot">
                <span role="status">
                  {opening ? "Opening…" : saved ? "Saved" : dirty && hasText ? (draftKept ? "Not saved yet · draft kept on this device" : "Not saved yet") : ""}
                </span>
                {draft.stored && !dirty && (
                  <button
                    type="button"
                    className="doc-link"
                    onClick={() => void summarize("“" + (draft.title.trim() || "Untitled") + "”", { entryId: draft.id })}
                    disabled={saving || opening}
                  >
                    Summarize this entry
                  </button>
                )}
                {draft.stored && !dirty && (
                  <MoveToSpace
                    kind="entry"
                    id={draft.id}
                    name="this entry"
                    spaceId={draft.spaceId}
                    disabled={saving || opening}
                    onMoved={(spaceId) => {
                      setDraft((before) => (before.id === draft.id ? { ...before, spaceId } : before));
                      reload();
                    }}
                    onError={setProblem}
                  />
                )}
                {draft.stored && (
                  <button type="button" className="doc-link" onClick={() => void remove()} disabled={saving}>Delete</button>
                )}
                <button type="submit" className="lib-upload" disabled={!hasText || saving || opening || tooLong}>
                  {saving ? "Saving…" : "Save entry"}
                </button>
              </div>
            </form>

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
                            <div className="journal-filters" role="group" aria-label="Search by">
                <span aria-hidden="true">Search by</span>
                {MODES.map((item) => (
                  <button key={item.id} type="button" aria-pressed={mode === item.id} onClick={() => chooseMode(item.id)}>
                    {item.label}
                  </button>
                ))}
              </div>
              <details className="journal-filter-box">
                <summary className={filtersOn > 0 ? "is-set" : undefined}>Filter{filtersOn > 0 ? ` (${filtersOn} on)` : ""}</summary>
                <div>
              <div className="journal-filters" role="group" aria-label="Filter by date">
                <span aria-hidden="true">Date</span>
                {FILTERS.map((item) => (
                  <button key={item.id} type="button" aria-pressed={filter === item.id && !selectedDay} onClick={() => { setFilter(item.id); setSelectedDay(null); }}>
                    {item.label}
                  </button>
                ))}
              </div>

              <div className="journal-filters" role="group" aria-label="Filter by mood">
                <span aria-hidden="true">Mood</span>
                {MOODS.map((item) => (
                  <button
                    key={item.value}
                    type="button"
                    aria-label={item.label}
                    title={item.label}
                    aria-pressed={moodFilter === item.value}
                    onClick={() => setMoodFilter(moodFilter === item.value ? 0 : item.value)}
                  >
                    {item.emoji}
                  </button>
                ))}
              </div>
              {(tagsSeen.length > 0 || (!!list && list.total > list.items.length)) && (
                <div className="journal-filters" role="group" aria-label="Filter by tag">
                  <span aria-hidden="true">Tag</span>
                  {tagsSeen.map((tag) => (
                    <button key={tag} type="button" aria-pressed={tagFilter === tag} onClick={() => setTagFilter(tagFilter === tag ? "" : tag)}>
                      #{tag}
                    </button>
                  ))}
                  {!!list && list.total > list.items.length && olderTags.length === 0 && (
                    <button type="button" onClick={loadAllTags}>All tags</button>
                  )}
                </div>
              )}
                </div>
              </details>
              {selectedDay && (
                <p className="journal-active">
                  <span>Showing {readableDate(selectedDay)}</span>
                  <button type="button" className="doc-link" onClick={() => setSelectedDay(null)}>Show all</button>
                </p>
              )}

              <div className="journal-filters" role="group" aria-label="Summarize">
                <span aria-hidden="true">AI summary</span>
                <button type="button" disabled={!list || list.total === 0 || summary?.state === "loading"} onClick={() => summarizePeriod("week")}>Summarize this week</button>
                <button type="button" disabled={!list || list.total === 0 || summary?.state === "loading"} onClick={() => summarizePeriod("month")}>Summarize this month</button>
                {typed && (
                  <button type="button" disabled={summary?.state === "loading"} onClick={() => void summarize("About “" + typed + "”", { topic: typed })}>
                    About “{typed}”
                  </button>
                )}
              </div>

              {summary && (
                <section className="journal-summary" ref={summaryRef} aria-label={"Summary: " + summary.label}>
                  <div className="journal-summary-head">
                    <strong>Summary · {summary.label}</strong>
                    <button type="button" className="doc-link" onClick={closeSummary}>Close</button>
                  </div>
                  {summary.state === "loading" && (
                    <p className="lib-loading" role="status"><span className="doc-spinner" aria-hidden="true" /> Writing the summary…</p>
                  )}
                  {summary.state === "error" && <p className="doc-error" role="alert"><span>{summary.problem}</span></p>}
                  {summary.state === "done" && summary.result && !summary.result.text && (
                    <p className="journal-empty">No entries to summarize.</p>
                  )}
                  {summary.state === "done" && summary.result?.text && (
                    <>
                      <SummaryText text={summary.result.text} />
                      <ul className="journal-summary-used" aria-label="Entries read">
                        {summary.result.used.map((entry, index) => (
                          <li key={entry.id}>
                            <span>J{index + 1} · {readableDate(entry.entryDate)} · </span>
                            <button
                              type="button"
                              className="doc-link"
                              onClick={() => void openEntry({ id: entry.id, title: entry.title, entryDate: entry.entryDate, preview: "" })}
                            >
                              {entry.title || "Untitled"}
                            </button>
                          </li>
                        ))}
                      </ul>
                      {summary.result.matched > summary.result.used.length && (
                        <p className="doc-hint">
                          Only the newest {summary.result.used.length} of {summary.result.matched} matching entries were read.
                        </p>
                      )}
                    </>
                  )}
                </section>
              )}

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
                          {moodFor(item.mood) && <span className="journal-item-mood" aria-label={"Mood " + moodFor(item.mood)?.label}>{moodFor(item.mood)?.emoji}</span>}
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
