import { useEffect, useImperativeHandle, useLayoutEffect, useRef, useState, type Ref } from "react";
import { readMarkdown, writeMarkdown } from "../services/richText";

type Format = "bold" | "italic" | "list";

const COMMANDS: Record<Format, string> = { bold: "bold", italic: "italic", list: "insertUnorderedList" };

const TOOLS: { id: Format; label: string; face: string }[] = [
  { id: "bold", label: "Bold", face: "B" },
  { id: "italic", label: "Italic", face: "I" },
  { id: "list", label: "Bulleted list", face: "•" },
];

const NONE = { bold: false, italic: false, list: false };

const isOn = (format: Format) => document.queryCommandState?.(COMMANDS[format]) ?? false;
const run = (command: string, value?: string) => document.execCommand?.(command, false, value);

export interface EditorHandle {
  focus: () => void;
}

// A writing box that shows real bold, italic and bullets. The browser's own
// editing commands do the formatting, so each button is an on/off switch and
// Enter continues a list. Give it a new `key` for another entry.
export function RichEditor({
  value,
  disabled,
  label,
  placeholder,
  onChange,
  footer,
  ref,
}: {
  value: string; // markdown
  disabled: boolean;
  label: string;
  placeholder: string;
  onChange: (markdown: string) => void;
  footer: React.ReactNode;
  ref?: Ref<EditorHandle>;
}) {
  const box = useRef<HTMLDivElement>(null);
  const shown = useRef<string | null>(null);
  const [active, setActive] = useState(NONE);

  useImperativeHandle(ref, () => ({ focus: () => box.current?.focus() }), []);

  // Only a value that did not come from typing is drawn: redrawing while the
  // user types would move the cursor
  useLayoutEffect(() => {
    if (box.current && value !== shown.current) {
      writeMarkdown(box.current, value);
      shown.current = value;
    }
  }, [value]);

  useEffect(() => {
    const follow = () => {
      const selection = window.getSelection();
      if (!selection?.anchorNode || !box.current?.contains(selection.anchorNode)) return;
      setActive({ bold: isOn("bold"), italic: isOn("italic"), list: isOn("list") });
    };

    document.addEventListener("selectionchange", follow);
    return () => document.removeEventListener("selectionchange", follow);
  }, []);

  const changed = () => {
    if (!box.current) return;
    const markdown = readMarkdown(box.current);
    shown.current = markdown;
    onChange(markdown);
  };

  const onEmptyBullet = () => {
    let node = window.getSelection()?.anchorNode ?? null;
    while (node && node !== box.current && node.nodeName !== "LI") node = node.parentNode;
    return node?.nodeName === "LI" && !node.textContent?.trim();
  };

  const format = (kind: Format) => {
    box.current?.focus();
    run("styleWithCSS", "false");

    if (kind !== "list") {
      // Choosing a style on a bullet nothing is written on ends the list
      if (onEmptyBullet()) run(COMMANDS.list);

      // One style at a time while writing
      const other = kind === "bold" ? "italic" : "bold";
      if (window.getSelection()?.isCollapsed && !isOn(kind) && isOn(other)) run(COMMANDS[other]);
    }

    run(COMMANDS[kind]);
    setActive({ bold: isOn("bold"), italic: isOn("italic"), list: isOn("list") });
    changed();
  };

  return (
    <>
      <div
        ref={box}
        className="journal-text"
        role="textbox"
        aria-multiline="true"
        aria-label={label}
        aria-disabled={disabled}
        data-placeholder={placeholder}
        data-empty={value === "" && !active.list}
        contentEditable={!disabled}
        suppressContentEditableWarning
        spellCheck
        onInput={changed}
        // Pasted or dropped content comes in as plain text only
        onPaste={(event) => {
          event.preventDefault();
          run("insertText", event.clipboardData.getData("text/plain"));
        }}
        onDrop={(event) => event.preventDefault()}
      />
      <div className="journal-tools">
        <div role="group" aria-label="Formatting">
          {TOOLS.map((tool) => (
            <button
              key={tool.id}
              type="button"
              className={"journal-tool is-" + tool.id}
              aria-label={tool.label}
              aria-pressed={active[tool.id]}
              title={tool.label}
              disabled={disabled}
              onMouseDown={(event) => event.preventDefault()} // keeps the cursor where it is
              onClick={() => format(tool.id)}
            >
              {tool.face}
            </button>
          ))}
        </div>
        {footer}
      </div>
    </>
  );
}
