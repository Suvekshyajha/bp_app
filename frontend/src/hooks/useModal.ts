import { useLayoutEffect, useRef } from "react";

// Opens a <dialog> as a real modal window for as long as it is on the page: the page behind it cannot be reached,
// and focus returns to where it was. Put the closing in the dialog's onCancel (the Esc key).
export function useModal() {
  const box = useRef<HTMLDialogElement>(null);

  // Layout effect: its cleanup runs while the dialog is still in the page, so the browser can give the focus back
  useLayoutEffect(() => {
    const dialog = box.current;
    if (!dialog) return;

    if (dialog.showModal) dialog.showModal();
    else dialog.setAttribute("open", ""); // no modal support (jsdom)

    return () => {
      if (dialog.close) dialog.close();
      else dialog.removeAttribute("open");
    };
  }, []);

  return box;
}
