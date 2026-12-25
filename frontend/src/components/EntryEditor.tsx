import type { RefObject } from "react";
import { MAX_CONTENT, type Draft } from "../services/journalList";
import { countWords, readableDate } from "../services/journalText";
import { plainText } from "../services/richText";
import { MoodPicker } from "./MoodPicker";
import { MoveToSpace } from "./MoveToSpace";
import { RichEditor } from "./RichEditor";
import { TagInput } from "./TagInput";

// The entry being written or changed. What is typed lives in the page, which saves it.
export function EntryEditor({
  draft, titleRef, saving, opening, saved, dirty, draftKept, hasText, problem, onChange, onSave, onDelete, onSummarize, onMoved, onMoveError,
}: {
  draft: Draft;
  titleRef: RefObject<HTMLInputElement | null>;
  saving: boolean;
  opening: boolean;
  saved: boolean;
  dirty: boolean;
  draftKept: boolean; // on this device
  hasText: boolean;
  problem: string | null;
  onChange: (part: Partial<Draft>) => void;
  onSave: () => void;
  onDelete: () => void;
  onSummarize: () => void;
  onMoved: (spaceId: string | null) => void;
  onMoveError: (text: string) => void;
}) {
  const words = countWords(plainText(draft.content));
  const tooLong = draft.content.length > MAX_CONTENT;

  return (
    <form
      className="journal-card"
      aria-labelledby="journal-editor-title"
      onSubmit={(event) => {
        event.preventDefault();
        onSave();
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
        onChange={(event) => onChange({ title: event.target.value })}
      />
      <RichEditor
        key={draft.id}
        value={draft.content}
        disabled={saving || opening}
        label="Entry text"
        placeholder="What would you like to remember? Start wherever you are…"
        onChange={(content) => onChange({ content })}
        footer={<span>{tooLong ? "Too long to save: please shorten it" : words === 1 ? "1 word" : words + " words"}</span>}
      />
      <div className="journal-meta">
        <div className="journal-meta-row">
          <span>Mood</span>
          <MoodPicker value={draft.mood} disabled={saving || opening} onChange={(mood) => onChange({ mood })} />
        </div>
        <div className="journal-meta-row">
          <span>Tags</span>
          <TagInput value={draft.tags} disabled={saving || opening} onChange={(tags) => onChange({ tags })} />
        </div>
      </div>
      {problem && <p className="doc-error" role="alert"><span>{problem}</span></p>}
      <div className="journal-foot">
        <span role="status">
          {opening ? "Opening…" : saved ? "Saved" : dirty && hasText ? (draftKept ? "Not saved yet · draft kept on this device" : "Not saved yet") : draft.mood && !hasText ? "Write a few words to save your mood" : ""}
        </span>
        {draft.stored && !dirty && (
          <button
            type="button"
            className="doc-link"
            onClick={onSummarize}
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
            onMoved={onMoved}
            onError={onMoveError}
          />
        )}
        {draft.stored && (
          <button type="button" className="doc-link" onClick={() => onDelete()} disabled={saving}>Delete</button>
        )}
        <button type="submit" className="lib-upload" disabled={!hasText || saving || opening || tooLong}>
          {saving ? "Saving…" : "Save entry"}
        </button>
      </div>
    </form>
  );
}
