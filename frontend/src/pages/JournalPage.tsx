import { useCallback, useEffect, useRef, useState } from "react";
import { UnauthorizedError, deleteJournalEntry, getJournal, getJournalEntry, saveJournalEntry } from "../api";
import type { JournalList, JournalSummary } from "../types";
import { PlusIcon, SearchIcon } from "../components/Icons";
import { WorkspaceShell } from "../components/WorkspaceShell";
import { applyFormat, countWords, dateRange, localDate, readableDate, type DateFilter, type Format } from "../services/journalText";

const RECENT = 5;
const ALL = 1000; // the most entries a user can keep
const SEARCH_DELAY_MS = 300;
const TOPIC_DELAY_MS = 700; // a topic search asks the AI service: wait for the whole word

const MODES: { id: "keyword" | "topic"; label: string }[] = [
  { id: "keyword", label: "Keyword" },
  { id: "topic", label: "Topic" },
];

const FILTERS: { id: DateFilter; label: string }[] = [
  { id: "all", label: "All" },
  { id: "week", label: "This week" },
  { id: "month", label: "This month" },
];

const TOOLS: { id: Format; label: string; face: string }[] = [
  { id: "bold", label: "Bold", face: "B" },
  { id: "italic", label: "Italic", face: "I" },
  { id: "list", label: "Bulleted list", face: "•" },
];

interface Draft {
  id: string;
  title: string;
  content: string;
  entryDate: string;
  stored: boolean; // the server has this entry
}

const freshDraft = (): Draft => ({
  id: crypto.randomUUID(), title: "", content: "", entryDate: localDate(new Date()), stored: false,
});

// The server explains itself in words; a bare status code is not for the user
const message = (failure: unknown, fallback: string) =>
  failure instanceof Error && !failure.message.startsWith("HTTP ") ? failure.message : fallback;

export function JournalPage({ displayName, onLogout }: { displayName: string; onLogout: () => void }) {
  const [draft, setDraft] = useState(freshDraft);
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  const [query, setQuery] = useState("");
  const [search, setSearch] = useState("");
  const [mode, setMode] = useState<"keyword" | "topic">("keyword");
  const [opening, setOpening] = useState(false);
  const [filter, setFilter] = useState<DateFilter>("all");
  const [showAll, setShowAll] = useState(false);
  const [list, setList] = useState<JournalList | null>(null);
  const [listError, setListError] = useState(false);
  const [version, setVersion] = useState(0); // raised to load the list again

  const titleRef = useRef<HTMLInputElement>(null);
  const textRef = useRef<HTMLTextAreaElement>(null);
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

    getJournal({
      query: search,
      ...(search ? { mode } : {}),
      ...dateRange(filter, new Date()),
      limit: showAll ? ALL : RECENT,
    })
      .then((found) => {
        if (!current) return;
        setList(found);
        setListError(false);
      })
      .catch((failure: unknown) => {
        if (current && !signedOut(failure)) setListError(true);
      });

    return () => {
      current = false;
    };
  }, [search, mode, filter, showAll, version, signedOut]);

  // Closing or reloading the tab would lose unsaved writing
  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  const hasText = Boolean(draft.title.trim() || draft.content.trim());
  const words = countWords(draft.content);
  const mayDiscard = () => !dirty || !hasText || window.confirm("Discard the writing you have not saved?");

  const change = (part: Partial<Draft>) => {
    setDraft((before) => ({ ...before, ...part }));
    setDirty(true);
    setSaved(false);
    setProblem(null);
  };

  const show = (next: Draft) => {
    setDraft(next);
    setDirty(false);
    setSaved(false);
    setProblem(null);
    titleRef.current?.focus();
    titleRef.current?.scrollIntoView?.({ block: "center" });
  };

  const startNew = () => {
    if (mayDiscard()) show(freshDraft());
  };

  const openEntry = async (item: JournalSummary) => {
    if (item.id === draft.id || !mayDiscard()) return;

    // A recent entry came with its text: open it at once
    if (item.content !== undefined) {
      show({ id: item.id, title: item.title, content: item.content, entryDate: item.entryDate, stored: true });
      return;
    }

    setOpening(true);
    setProblem(null);

    try {
      show({ ...(await getJournalEntry(item.id)), stored: true });
    } catch (failure) {
      if (!signedOut(failure)) setProblem("Could not open that entry. Please try again.");
    } finally {
      setOpening(false);
    }
  };

  const save = async () => {
    if (!hasText || saving) return;

    const sent = draft;
    setSaving(true);
    setProblem(null);

    try {
      await saveJournalEntry(sent.id, { title: sent.title, content: sent.content, entryDate: sent.entryDate });
      // Ready for the next entry; the saved one is in the list
      setDraft(freshDraft());
      setDirty(false);
      setSaved(true);
      titleRef.current?.focus();
      setVersion((value) => value + 1);
    } catch (failure) {
      // The draft stays exactly as it was
      if (!signedOut(failure)) setProblem(message(failure, "The entry was not saved. Please try again."));
    } finally {
      setSaving(false);
    }
  };

  const remove = async () => {
    if (!window.confirm("Delete this entry? This cannot be undone.")) return;

    try {
      await deleteJournalEntry(draft.id);
      show(freshDraft());
      setVersion((value) => value + 1);
    } catch (failure) {
      if (!signedOut(failure)) setProblem("The entry was not deleted. Please try again.");
    }
  };

  const format = (kind: Format) => {
    const area = textRef.current;
    if (!area) return;
    const next = applyFormat(draft.content, area.selectionStart, area.selectionEnd, kind);
    change({ content: next.text });
    window.requestAnimationFrame(() => {
      area.focus();
      area.setSelectionRange(next.start, next.end);
    });
  };

  const narrowed = Boolean(search) || filter !== "all";

  return (
    <WorkspaceShell current="journal" title="Journal" displayName={displayName} onLogout={onLogout} canLeave={mayDiscard}>
      <main className="library-page journal-page">
        <div className="journal-inner">
          <header className="journal-head">
            <div>
              <span className="journal-kicker">YOUR SPACE</span>
              <h1>Journal</h1>
              <p>A place to capture thoughts and return to them later.</p>
            </div>
            <button type="button" className="lib-upload" onClick={startNew} disabled={saving}>
              <PlusIcon /> New entry
            </button>
          </header>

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
              <textarea
                ref={textRef}
                name="journal-text"
                className="journal-text"
                aria-label="Entry text"
                placeholder="What would you like to remember? Start wherever you are…"
                maxLength={10000}
                value={draft.content}
                disabled={saving || opening}
                onChange={(event) => change({ content: event.target.value })}
              />
              <div className="journal-tools">
                <div role="group" aria-label="Formatting">
                  {TOOLS.map((tool) => (
                    <button
                      key={tool.id}
                      type="button"
                      className={"journal-tool is-" + tool.id}
                      aria-label={tool.label}
                      title={tool.label}
                      disabled={saving}
                      onClick={() => format(tool.id)}
                    >
                      {tool.face}
                    </button>
                  ))}
                </div>
                <span>{words === 1 ? "1 word" : words + " words"}</span>
              </div>
              {problem && <p className="doc-error" role="alert"><span>{problem}</span></p>}
              <div className="journal-foot">
                <span role="status">{opening ? "Opening…" : saved ? "Saved" : "This entry belongs in your Journal."}</span>
                {draft.stored && (
                  <button type="button" className="doc-link" onClick={() => void remove()} disabled={saving}>Delete</button>
                )}
                <button type="submit" className="lib-upload" disabled={!hasText || saving || opening}>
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
                  type="search"
                  name="journal-search"
                  className="lib-search"
                  aria-label={mode === "topic" ? "Search entries by topic" : "Search entries by keyword"}
                  placeholder={mode === "topic" ? "A topic, such as work or family" : "Words in a title or text"}
                  maxLength={100}
                  value={query}
                  onChange={(event) => setQuery(event.target.value)}
                />
              </div>
              <div className="journal-filters" role="group" aria-label="Search by">
                <span aria-hidden="true">Search by</span>
                {MODES.map((item) => (
                  <button key={item.id} type="button" aria-pressed={mode === item.id} onClick={() => setMode(item.id)}>
                    {item.label}
                  </button>
                ))}
              </div>
              <div className="journal-filters" role="group" aria-label="Filter by date">
                <span aria-hidden="true">Date</span>
                {FILTERS.map((item) => (
                  <button key={item.id} type="button" aria-pressed={filter === item.id} onClick={() => setFilter(item.id)}>
                    {item.label}
                  </button>
                ))}
              </div>

              {listError && (
                <p className="doc-error" role="alert">
                  <span>
                    {mode === "topic" && search
                      ? "Topic search is not available right now. Try Keyword."
                      : "Could not load your entries."}
                  </span>
                  <button type="button" className="doc-link" onClick={() => setVersion((value) => value + 1)}>Try again</button>
                </p>
              )}
              {!list && !listError && <p className="lib-loading">Loading…</p>}
              {!listError && list && list.items.length === 0 && (
                <p className="journal-empty">
                  {narrowed ? "No entries match." : "No entries yet. Write your first entry."}
                </p>
              )}
              {!listError && list && list.items.length > 0 && (
                <ul className="journal-list">
                  {list.items.map((item) => (
                    <li key={item.id}>
                      <button type="button" aria-current={item.id === draft.id ? "true" : undefined} onClick={() => void openEntry(item)}>
                        <strong>{item.title || "Untitled"}</strong>
                        <time dateTime={item.entryDate}>{readableDate(item.entryDate)}</time>
                        <span>{item.preview}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
              {list && !showAll && list.matched > list.items.length && (
                <button type="button" className="doc-link" onClick={() => setShowAll(true)}>View all entries</button>
              )}
            </section>
          </div>
        </div>
      </main>
    </WorkspaceShell>
  );
}
