import { GlobeIcon } from "./Icons";
import { safeLink, type WebSource } from "./webSources";

// No site icons: loading them would tell those sites what is being read
export function WebSources({ items }: { items: WebSource[] }) {
  if (items.length === 0) return null;

  const query = items[0].source.web_query;

  return (
    <section className="web-sources">
      <div className="web-head">
        <GlobeIcon />
        <strong>From the web</strong>
        {query && <span className="web-query">Searched online for: “{query}”</span>}
      </div>
      <ul aria-label="Web sources">
        {items.map(({ number, source }) => {
          const link = safeLink(source.url);
          const site = source.filename || "web page";
          const card = (
            <>
              <span className="web-tile" aria-hidden="true">{site.charAt(0).toUpperCase()}</span>
              <span className="web-text">
                <span className="web-title">{source.section_title || site}</span>
                <span className="web-meta">
                  <span className="web-site">{site}</span>
                  <span className={"web-number" + (number ? "" : " is-uncited")}>
                    {number ? "Source " + number : "Also found"}
                  </span>
                </span>
              </span>
              {link && <span className="web-arrow" aria-hidden="true">↗</span>}
            </>
          );

          return (
            <li key={source.url}>
              {link ? (
                <a className="web-card" href={link} target="_blank" rel="noopener noreferrer nofollow" title={link}>
                  {card}
                </a>
              ) : (
                <span className="web-card">{card}</span>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}
