import type { JournalList, JournalSummary } from "../types";
import { localDate } from "./journalText";

export const MAX_CONTENT = 10000; // characters of one entry

// While the server answers: what is already on screen that fits the new search
export function narrowedHere(list: JournalList, query: string, mood: number, tag: string, day: string | null): JournalList {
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
export function withEntry(list: JournalList, entry: JournalSummary, isNew: boolean, most: number): JournalList {
  const items = [entry, ...list.items.filter((item) => item.id !== entry.id)]
    .sort((a, b) => b.entryDate.localeCompare(a.entryDate))
    .slice(0, most);
  const added = isNew ? 1 : 0;
  return { items, total: list.total + added, matched: list.matched + added };
}

export interface Draft {
  id: string;
  title: string;
  content: string;
  entryDate: string;
  stored: boolean; // the server has this entry
  mood: number; // 1 to 5, 0 = none given
  tags: string[];
  spaceId?: string | null; // of an entry the server has
}

export const freshDraft = (): Draft => ({
  id: crypto.randomUUID(), title: "", content: "", entryDate: localDate(new Date()), stored: false, mood: 0, tags: [],
});

// The server explains itself in words; a bare status code is not for the user
export const message = (failure: unknown, fallback: string) =>
  failure instanceof Error && !failure.message.startsWith("HTTP ") ? failure.message : fallback;
