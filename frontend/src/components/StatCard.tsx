import type { ReactNode } from "react";

// One headline number of the Tracker dashboard
export function StatCard({ icon, title, label, hint, children }: {
  icon: ReactNode;
  title: string;
  label?: string; // the accessible name, when it differs from the title
  hint?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="journal-card tracker-stat-card" aria-label={label ?? title}>
      <div className="tracker-stat-top">
        <span className="tracker-stat-icon">{icon}</span>
        <h2>{title}</h2>
      </div>
      <div className="tracker-stat-value">{children}</div>
      {hint && <p className="tracker-stat">{hint}</p>}
    </section>
  );
}
