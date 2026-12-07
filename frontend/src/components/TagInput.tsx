import { useState } from "react";
import { MAX_TAGS, MAX_TAG_CHARS, normalizeTag } from "../services/journalTags";

// The user's own labels. Enter or a comma adds one; Backspace on an empty box removes the last.
export function TagInput({
  value, onChange, disabled = false,
}: { value: string[]; onChange: (tags: string[]) => void; disabled?: boolean }) {
  const [text, setText] = useState("");
  const full = value.length >= MAX_TAGS;

  const add = () => {
    const tag = normalizeTag(text);
    setText("");
    if (tag && !value.includes(tag) && !full) onChange([...value, tag]);
  };

  return (
    <div className="tag-input">
      {value.map((tag) => (
        <span className="tag-chip" key={tag}>
          #{tag}
          <button
            type="button"
            aria-label={"Remove tag " + tag}
            disabled={disabled}
            onClick={() => onChange(value.filter((item) => item !== tag))}
          >
            ×
          </button>
        </span>
      ))}
      {!full && (
        <input
          aria-label="Add a tag"
          placeholder={value.length ? "" : "Add a tag, then Enter"}
          maxLength={MAX_TAG_CHARS}
          value={text}
          disabled={disabled}
          onChange={(event) => setText(event.target.value.replace(/,/g, ""))}
          onBlur={add}
          onKeyDown={(event) => {
            if (event.key === "Enter" || event.key === ",") {
              event.preventDefault();
              add();
            } else if (event.key === "Backspace" && !text && value.length) {
              onChange(value.slice(0, -1));
            }
          }}
        />
      )}
    </div>
  );
}
