// An unsaved journal entry is kept on this device, so a closed tab, a crash or
// a failed save does not lose the writing. One draft at a time. It is cleared
// when the entry is saved, discarded, or the user logs out, and it belongs to
// the user who wrote it: another account never sees it.

import { getUserId } from "./identity";
import { safeGetJson, safeRemove, safeSetJson } from "./storage";

export const JOURNAL_DRAFT_KEY = "day2.journalDraft";

export interface SavedDraft {
  userId: string;
  id: string;
  title: string;
  content: string;
  entryDate: string;
  stored: boolean; // the server already has this entry (an edit, not a new one)
  mood?: number; // 1 to 5, 0 or missing = none
  tags?: string[];
  savedAt: number; // milliseconds since 1970
}

type DraftText = Omit<SavedDraft, "userId" | "savedAt">;

function isDraft(value: unknown): value is SavedDraft {
  if (!value || typeof value !== "object") return false;
  const draft = value as Record<string, unknown>;

  return (
    typeof draft.userId === "string" &&
    typeof draft.id === "string" &&
    typeof draft.title === "string" &&
    typeof draft.content === "string" &&
    typeof draft.entryDate === "string" &&
    typeof draft.stored === "boolean" &&
    typeof draft.savedAt === "number" &&
    (draft.mood === undefined || typeof draft.mood === "number") &&
    (draft.tags === undefined || (Array.isArray(draft.tags) && draft.tags.every((t) => typeof t === "string")))
  );
}

export function saveJournalDraft(draft: DraftText, now = Date.now()): boolean {
  const userId = getUserId();
  if (!userId || !(draft.title.trim() || draft.content.trim())) return false;

  return safeSetJson(JOURNAL_DRAFT_KEY, { ...draft, userId, savedAt: now } satisfies SavedDraft);
}

// The draft of the signed-in user, or null. Someone else's is removed.
export function loadJournalDraft(): SavedDraft | null {
  const found = safeGetJson<unknown>(JOURNAL_DRAFT_KEY);
  if (found === null) return null;

  const userId = getUserId();
  if (!isDraft(found) || !userId || found.userId !== userId) {
    safeRemove(JOURNAL_DRAFT_KEY);
    return null;
  }

  return found;
}

export function clearJournalDraft(): void {
  safeRemove(JOURNAL_DRAFT_KEY);
}
