import { useEffect, useRef, useState, type ReactNode } from "react";

// The actions of a row that are not used every time, behind one "…" button
export function MoreMenu({ label, children }: { label: string; children: ReactNode }) {
  const box = useRef<HTMLDetailsElement>(null);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    if (!open) return;

    const close = () => {
      if (box.current) box.current.open = false;
    };
    const onPointer = (event: PointerEvent) => {
      if (!box.current?.contains(event.target as Node)) close();
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || document.querySelector("dialog[open]")) return;

      close();
      box.current?.querySelector("summary")?.focus();
    };

    document.addEventListener("pointerdown", onPointer);
    document.addEventListener("keydown", onKey);

    return () => {
      document.removeEventListener("pointerdown", onPointer);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  return (
    <details ref={box} className="more-menu" onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary aria-label={label} title="More">…</summary>
      <div className="more-menu-items">{children}</div>
    </details>
  );
}
