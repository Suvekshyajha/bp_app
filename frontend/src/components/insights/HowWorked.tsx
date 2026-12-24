import type { ReactNode } from "react";

// One plain sentence or two on where a section's numbers come from, out of the way until it is asked for
export function HowWorked({ children }: { children: ReactNode }) {
  return (
    <details className="insights-how">
      <summary>How is this worked out?</summary>
      <p>{children}</p>
    </details>
  );
}
