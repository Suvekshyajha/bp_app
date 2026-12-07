import { useEffect, useRef } from "react";
import { writeMarkdown } from "../services/richText";

// A summary written by the model: bold, italic and bullets are shown, and the
// text is only ever set as text, so nothing in it can become markup
export function SummaryText({ text }: { text: string }) {
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (box.current) writeMarkdown(box.current, text);
  }, [text]);

  return <div ref={box} className="journal-summary-text" />;
}
