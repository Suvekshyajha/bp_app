import { useEffect, useRef } from "react";

// The sliding menu of a small screen: focus goes into it, Esc closes it, and focus returns to the button that
// opened it. Give the page behind it `inert={open}`, so Tab stays in the menu.
export function useSideMenu(open: boolean, close: () => void) {
  const menu = useRef<HTMLDivElement>(null);
  const closing = useRef(close);

  useEffect(() => {
    closing.current = close;
  });

  useEffect(() => {
    if (!open) return;

    const before = document.activeElement;
    menu.current?.querySelector<HTMLElement>("button:not(:disabled), a[href]")?.focus();

    const onKey = (event: KeyboardEvent) => {
      // A window over the menu (Go to, Your spaces) takes the key first
      if (event.key === "Escape" && !document.querySelector("dialog[open]")) closing.current();
    };
    // Turned to a wide screen, the menu is an ordinary sidebar again
    const wide = window.matchMedia?.("(min-width: 761px)");
    const onWide = () => wide.matches && closing.current();

    document.addEventListener("keydown", onKey);
    wide?.addEventListener?.("change", onWide);

    return () => {
      document.removeEventListener("keydown", onKey);
      wide?.removeEventListener?.("change", onWide);
      if (before instanceof HTMLElement) before.focus();
    };
  }, [open]);

  return menu;
}
