import { prefersStill } from "./sparks";

const LASTS = 420; // ms

// Runs `change` (which sets the other theme) and lets the new colours spread from the button. In a browser that cannot
// do this, or for someone who wants less motion, the colours simply change.
export function revealFrom(button: Element, change: () => void): void {
  if (prefersStill() || typeof document.startViewTransition !== "function") {
    change();
    return;
  }

  const box = button.getBoundingClientRect();
  const x = box.left + box.width / 2;
  const y = box.top + box.height / 2;
  const far = Math.hypot(Math.max(x, window.innerWidth - x), Math.max(y, window.innerHeight - y));

  document
    .startViewTransition(change)
    .ready.then(() => {
      document.documentElement.animate(
        { clipPath: [`circle(0 at ${x}px ${y}px)`, `circle(${far}px at ${x}px ${y}px)`] },
        { duration: LASTS, easing: "ease-out", pseudoElement: "::view-transition-new(root)" },
      );
    })
    .catch(() => undefined); // skipped, for example in a hidden tab: the theme has changed all the same
}
