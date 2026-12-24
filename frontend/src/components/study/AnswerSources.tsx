import type { RetrievedMessage } from "../../types";
import { citationOrder } from "../citations";

// The passages that a text cites, by file and page, under the same numbers as its labels. Each opens to the
// exact text.
export function AnswerSources({ text, sources }: { text: string; sources: RetrievedMessage[] }) {
  const cited = [...citationOrder(text, sources.length)].sort(([, a], [, b]) => a - b);
  if (cited.length === 0) return null;

  return (
    <div className="study-cited">
      <h4>Sources</h4>
      <ul>
        {cited.map(([place, shown]) => {
          const { filename, page, content } = sources[place - 1].payload ?? {};

          return (
            <li key={place}>
              <details>
                <summary>
                  <b>{shown}</b>
                  <span>
                    {filename ?? "Document"}
                    {page ? " · page " + page : ""}
                  </span>
                </summary>
                <blockquote>{content}</blockquote>
              </details>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
