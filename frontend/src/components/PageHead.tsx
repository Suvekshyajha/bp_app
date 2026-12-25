import type { ReactNode } from "react";

// The heading of every page beside the chat: one size, one place. `children` are the page's own controls, on the right.
export function PageHead({ title, text, children }: { title: string; text: ReactNode; children?: ReactNode }) {
  return (
    <header className="page-head">
      <div>
        <h1>{title}</h1>
        <p>{text}</p>
      </div>
      {children}
    </header>
  );
}
