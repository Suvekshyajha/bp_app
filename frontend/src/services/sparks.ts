// A short burst of small shapes where something was just finished: a habit, a checklist item, the day's flashcards.
// Decoration only: it is hidden from screen readers, takes no clicks, removes itself, and is left out for anyone who
// asked their device for less motion.

const COUNT = 14;
const LASTS = 700; // ms
const RECENT = 15_000; // an older click is not where this happened

let clicked: { x: number; y: number; at: number } | null = null;

export const prefersStill = (): boolean => window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;

// A button can be gone by the time the save has finished, so its place is remembered when it is pressed
document.addEventListener(
  "click",
  (event) => {
    if (!(event.target instanceof Element)) return;

    const box = event.target.getBoundingClientRect();
    clicked = { x: box.left + Math.min(box.width / 2, 60), y: box.top + box.height / 2, at: Date.now() };
  },
  true,
);

export function burst(): void {
  if (prefersStill() || typeof document.body.animate !== "function") return;

  const { x, y } = clicked && Date.now() - clicked.at < RECENT ? clicked : { x: window.innerWidth / 2, y: window.innerHeight / 3 };
  const layer = document.createElement("div");

  layer.className = "sparks";
  layer.setAttribute("aria-hidden", "true");
  layer.style.left = x + "px";
  layer.style.top = y + "px";
  document.body.append(layer);

  for (let i = 0; i < COUNT; i++) {
    const spark = document.createElement("i");
    const angle = (2 * Math.PI * i) / COUNT + Math.random() * 0.4;
    const far = 34 + Math.random() * 34;

    layer.append(spark);
    spark.animate(
      [
        { transform: "translate(0, 0) scale(0.4)", opacity: 1 },
        { transform: `translate(${Math.cos(angle) * far}px, ${Math.sin(angle) * far + 14}px) rotate(${angle * 90}deg) scale(1)`, opacity: 0 },
      ],
      { duration: LASTS, easing: "cubic-bezier(0.2, 0.7, 0.2, 1)", fill: "forwards" },
    );
  }

  window.setTimeout(() => layer.remove(), LASTS + 50);
}
