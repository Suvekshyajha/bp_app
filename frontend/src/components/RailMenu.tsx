import { useEffect, useRef, useState, type ReactNode } from "react";

// A button of the side menu that opens a few links beside it. Esc closes them and gives the focus back;
// so does a press elsewhere, choosing one, or moving on with Tab.
export function RailMenu({ label, name, className = "", children }: {
  label: string; // said by a screen reader
  name: ReactNode; // what the button shows
  className?: string;
  children: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return;

    const onPointer = (event: PointerEvent) => {
      if (!box.current?.contains(event.target as Node)) setOpen(false);
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || document.querySelector("dialog[open]")) return;

      event.stopPropagation(); // on a phone the same key would close the whole menu too
      setOpen(false);
      button.current?.focus();
    };

    document.addEventListener("pointerdown", onPointer);
    document.addEventListener("keydown", onKey, true);

    return () => {
      document.removeEventListener("pointerdown", onPointer);
      document.removeEventListener("keydown", onKey, true);
    };
  }, [open]);

  return (
    <div
      ref={box}
      className="rail-menu"
      onBlur={(event) => {
        if (event.relatedTarget && !event.currentTarget.contains(event.relatedTarget)) setOpen(false);
      }}
    >
      <button ref={button} type="button" className={"workspace-link " + className} aria-label={label} aria-expanded={open} onClick={() => setOpen(!open)}>
        {name}
      </button>
      {open && <div className="rail-menu-items" role="group" aria-label={label} onClick={() => setOpen(false)}>{children}</div>}
    </div>
  );
}
