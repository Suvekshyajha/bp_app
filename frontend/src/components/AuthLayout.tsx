import type { ReactNode } from "react";
import { CheckIcon, LogoIcon } from "./Icons";
import { ThemeToggle } from "./ThemeToggle";

// The three steps of getting back in, shown beside the form so the person always knows where they are.
// Pictures and words only: nothing here can be used.
const STEPS = ["Ask for a link", "Open the email", "Choose a new password"];

// `step` is the one in progress (1 to 3); 4 means all three are done.
export function AuthLayout({
  step,
  steps = STEPS,
  title = "Back in a few quiet steps.",
  copy = "We email you a one-time link. Your chats, documents and memories stay exactly as you left them.",
  label: name = "Steps to a new password",
  children,
}: {
  step: 1 | 2 | 3 | 4;
  steps?: string[];
  title?: string;
  copy?: string;
  label?: string;
  children: ReactNode;
}) {
  return (
    <main className="login-page">
      <ThemeToggle className="theme-toggle--corner" />

      <aside className="login-aside">
        <div className="login-brand">
          <div className="brand-mark brand-mark--large" aria-hidden="true"><LogoIcon /></div>
          <span className="brand-name">Info<strong>Mate</strong></span>
        </div>

        <div className="login-context">
          <p className="login-context-title">{title}</p>
          <p className="login-context-copy">
            {copy}
          </p>

          <ol className="auth-steps" aria-label={name}>
            {steps.map((label, index) => {
              const number = index + 1;
              const state = number < step ? "done" : number === step ? "current" : "todo";

              return (
                <li key={label} className={`auth-step auth-step--${state}`} aria-current={state === "current" ? "step" : undefined}>
                  <span className="auth-step-mark" aria-hidden="true">{state === "done" ? <CheckIcon /> : number}</span>
                  <span className="auth-step-label">
                    {label}
                    {state === "done" && <span className="sr-only"> (done)</span>}
                  </span>
                </li>
              );
            })}
          </ol>
        </div>

        <p className="login-context-footer">A private place for your conversations and files.</p>
      </aside>

      <div className="login-main">
        <section className="login-card auth-card">{children}</section>
      </div>
    </main>
  );
}

// The round picture above a heading: what this screen is about, in one glance.
export function AuthBadge({ tone = "primary", children }: { tone?: "primary" | "success" | "warning"; children: ReactNode }) {
  return <div className={`auth-badge auth-badge--${tone}`} aria-hidden="true">{children}</div>;
}
