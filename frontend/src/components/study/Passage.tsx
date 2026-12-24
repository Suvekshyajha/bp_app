import { useState } from "react";

// The piece of the notes behind a card or a quiz question, on request
export function Passage({ passage, name, page, startOpen = false }: {
  passage: string;
  name: string;
  page: number | null;
  startOpen?: boolean;
}) {
  const [open, setOpen] = useState(startOpen);

  return (
    <div className="flash-source">
      <button type="button" className="study-link" aria-expanded={open} onClick={() => setOpen((value) => !value)}>
        {open ? "Hide source" : "Show source"}
      </button>
      {open && (
        <figure>
          <blockquote>{passage}</blockquote>
          <figcaption>
            {name}
            {page !== null ? " · page " + page : ""}
          </figcaption>
        </figure>
      )}
    </div>
  );
}
