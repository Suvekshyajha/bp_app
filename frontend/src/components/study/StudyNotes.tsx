import type { ReactNode } from "react";

// What a part of the page shows when it has nothing yet, with what to do next
export function EmptyState({ icon, title, children, actions }: {
  icon: ReactNode;
  title: string;
  children: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <div className="study-blank">
      <span className="study-blank-icon" aria-hidden="true">
        {icon}
      </span>
      <h3>{title}</h3>
      <p>{children}</p>
      {actions && <div className="study-row">{actions}</div>}
    </div>
  );
}

export function ErrorNote({ text, onRetry }: { text: string; onRetry?: () => void }) {
  return (
    <div className="study-problem">
      <p role="alert">{text}</p>
      {onRetry && (
        <button type="button" className="study-button" onClick={onRetry}>
          Try again
        </button>
      )}
    </div>
  );
}

// Something the model is writing: it can take a while, so the page says that it is at work
export function WaitingNote({ title, text = "This can take up to two minutes for long notes." }: { title: string; text?: string }) {
  return (
    <div className="study-wait" role="status">
      <span className="study-spinner" aria-hidden="true" />
      <p>
        <strong>{title}</strong>
        <span>{text}</span>
      </p>
    </div>
  );
}
