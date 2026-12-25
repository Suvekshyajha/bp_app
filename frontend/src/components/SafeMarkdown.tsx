import { createContext, useContext, type ComponentPropsWithoutRef } from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import type { RetrievedMessage } from "../types";
import { Citation } from "./Citation";
import { remarkCitations } from "./citations";

const NO_SOURCES: RetrievedMessage[] = [];

// The excerpts the shown answer may cite. A context, so the Markdown
// components below never change and an open popover survives a re-render.
const SourcesContext = createContext<RetrievedMessage[]>(NO_SOURCES);

// <cite> elements are only made by remarkCitations: raw HTML in an answer is
// never rendered
function CitationElement(props: ComponentPropsWithoutRef<"cite">) {
  const data = props as { "data-cite"?: string; "data-shown"?: string; "data-claim"?: string };
  const sources = useContext(SourcesContext);
  const number = Number(data["data-cite"]);
  const source = sources[number - 1]?.payload;

  if (!source) return null;

  return <Citation number={Number(data["data-shown"])} claim={data["data-claim"] ?? ""} source={source} />;
}

// Model output is untrusted. The browser loads an image on its own, with no
// click, so an image address can carry private text out. Images are never
// rendered, and a link is shown as plain text plus its real address, so the
// user sees where it goes and nothing is loaded or clickable.
const SAFE_MARKDOWN_COMPONENTS: Components = {
  cite: CitationElement,
  // A wide block scrolls sideways: the keyboard has to reach it to do that
  pre: ({ children }) => <pre tabIndex={0} role="region" aria-label="Code">{children}</pre>,
  img: ({ alt }) => <span>{alt ? `[image: ${alt}]` : "[image removed]"}</span>,
  a: ({ href, children }) => {
    // A bare URL (autolinked by remark-gfm) already shows its own address
    const showsAddress = typeof children === "string" && children === href;
    return (
      <span>
        {children}
        {href && !showsAddress ? ` (${href})` : ""}
      </span>
    );
  },
};

// Text a model wrote, shown as Markdown with the rules above. `sources` are what its [C1] labels count.
export function SafeMarkdown({ text, sources = NO_SOURCES }: { text: string; sources?: RetrievedMessage[] }) {
  return (
    <div className="markdown-content">
      <SourcesContext.Provider value={sources}>
        <ReactMarkdown
          remarkPlugins={[remarkGfm, [remarkCitations, sources.length]]}
          components={SAFE_MARKDOWN_COMPONENTS}
        >
          {text}
        </ReactMarkdown>
      </SourcesContext.Provider>
    </div>
  );
}
