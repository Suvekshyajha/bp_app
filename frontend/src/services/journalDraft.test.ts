import { beforeEach, describe, expect, it } from "vitest";
import { clearJournalDraft, JOURNAL_DRAFT_KEY, loadJournalDraft, saveJournalDraft } from "./journalDraft";

const IDENTITY_KEY = "day2.identity";
const signIn = (userId: string) =>
  window.localStorage.setItem(
    IDENTITY_KEY,
    JSON.stringify({ userId, displayName: "A", email: "a@example.com" }),
  );
const entry = { id: "e1", title: "Day", content: "Wrote **this**", entryDate: "2026-03-05", stored: false };

describe("journal draft", () => {
  beforeEach(() => {
    window.localStorage.clear();
    signIn("user-1");
  });

  it("keeps unsaved writing and gives it back", () => {
    expect(saveJournalDraft(entry, 123)).toBe(true);

    expect(loadJournalDraft()).toEqual({ ...entry, userId: "user-1", savedAt: 123 });
  });

  it("does not keep an empty entry", () => {
    expect(saveJournalDraft({ ...entry, title: " ", content: "" })).toBe(false);

    expect(loadJournalDraft()).toBeNull();
  });

  it("is cleared on request", () => {
    saveJournalDraft(entry);
    clearJournalDraft();

    expect(loadJournalDraft()).toBeNull();
  });

  it("never shows one user's draft to another, and removes it", () => {
    saveJournalDraft(entry);
    signIn("user-2");

    expect(loadJournalDraft()).toBeNull();
    expect(window.localStorage.getItem(JOURNAL_DRAFT_KEY)).toBeNull();
  });

  it("ignores a damaged value", () => {
    window.localStorage.setItem(JOURNAL_DRAFT_KEY, JSON.stringify({ title: 5 }));

    expect(loadJournalDraft()).toBeNull();
  });

  it("keeps nothing when nobody is signed in", () => {
    window.localStorage.removeItem(IDENTITY_KEY);

    expect(saveJournalDraft(entry)).toBe(false);
  });
});
