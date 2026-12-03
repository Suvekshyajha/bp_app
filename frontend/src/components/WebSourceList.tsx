import { useId, useState } from "react";
import { safeLink, type WebSource } from "./webSources";

const SHOWN = 2; // cited sources visible before the list is opened

const plural = (count: number, word: string) => `${count} ${word}${count === 1 ? "" : "s"}`;

// No site icons: loading them would tell those sites what is being read
export function WebSources({ items }: { items: WebSource[] }) {
  const [open, setOpen] = useState(false);
  const listId = useId();

  if (items.length === 0) return null;

  const query = items[0].source.web_query;
  const first = items.filter((item) => item.number !== null).slice(0, SHOWN);
  const hidden = items.length - first.length;

  return (
    <section className="web-sources">
      <div className="web-head">
        <strong>From the web</strong>
        {query && (
          <span className="web-query" title={`Searched online for: ${query}`}>“{query}”</span>
        )}
        <span className="web-count">{plural(items.length, "result")}</span>
      </div>
      <ul aria-label="Web sources" id={listId}>
        {(open ? items : first).map(({ number, source }) => {
          const link = safeLink(source.url);
          // The address's own host: where the link really goes
          const site = link ? new URL(link).hostname.replace(/^www\./, "") : source.filename || "web page";
          const row = (
            <>
              <span className={"web-number" + (number ? "" : " is-uncited")} aria-hidden="true">
                {number ?? "·"}
              </span>
              <span className="sr-only">{number ? `Source ${number}: ` : "Also found: "}</span>
              <span className="web-title">{source.section_title || source.filename || site}</span>
              <span className="web-site">{site}</span>
              {link && <span className="web-arrow" aria-hidden="true">↗</span>}
            </>
          );

          return (
            <li key={source.url}>
              {link ? (
                <a className="web-row" href={link} target="_blank" rel="noopener noreferrer nofollow" title={link}>
                  {row}
                </a>
              ) : (
                <span className="web-row">{row}</span>
              )}
            </li>
          );
        })}
      </ul>
      {hidden > 0 && (
        <button
          type="button"
          className="web-more"
          aria-expanded={open}
          aria-controls={listId}
          onClick={() => setOpen((value) => !value)}
        >
          {open ? "Show fewer sources" : first.length ? `+ ${plural(hidden, "more source")}` : `Show ${plural(hidden, "source")}`}
        </button>
      )}
    </section>
  );
}
