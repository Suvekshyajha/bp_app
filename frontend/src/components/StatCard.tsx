import type { ReactNode } from "react";

// One headline number of the Tracker dashboard
export function StatCard({ title, label, hint, children }: {
  title: string;
  label?: string; // the accessible name, when it differs from the title
  hint?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="tracker-stat-card" aria-label={label ?? title}>
      <h2>{title}</h2>
      <div className="tracker-stat-value">{children}</div>
      {hint && <p className="tracker-stat">{hint}</p>}
    </section>
  );
}
