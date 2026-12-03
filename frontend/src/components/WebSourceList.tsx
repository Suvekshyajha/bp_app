import { safeLink, type WebSource } from "./webSources";

export function WebSources({ items }: { items: WebSource[] }) {
  if (items.length === 0) return null;

  const query = items[0].source.web_query;

  return (
    <div className="web-sources">
      {query && <p className="web-query">Searched online for: “{query}”</p>}
      <ul aria-label="Web sources">
        {items.map(({ number, source }) => {
          const link = safeLink(source.url);
          const title = source.section_title || source.filename || "Web page";

          return (
            <li key={source.url}>
              <span className="web-number">{number ? "Source " + number : "Also found"}</span>
              {link ? (
                <a href={link} target="_blank" rel="noopener noreferrer nofollow">{title}</a>
              ) : (
                <span>{title}</span>
              )}
              <span className="web-site">{source.filename}</span>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
