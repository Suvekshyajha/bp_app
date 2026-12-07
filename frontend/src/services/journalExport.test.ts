import { describe, expect, it } from "vitest";
import type { JournalEntry } from "../types";
import { toMarkdown, toPrintHtml } from "./journalExport";

const entries: JournalEntry[] = [
  { id: "b", title: "", content: "Second day <b>bold</b> & more", entryDate: "2026-03-06", mood: 4, tags: ["work", "<i>x</i>"] },
  { id: "a", title: "First day", content: "- one\n- two", entryDate: "2026-03-05" },
];

describe("journal export", () => {
  it("writes Markdown, oldest entry first, with the date and an Untitled fallback", () => {
    const text = toMarkdown(entries, "7 Dec 2026");

    expect(text.startsWith("# Journal\n\nExported 7 Dec 2026 · 2 entries")).toBe(true);
    expect(text.indexOf("## First day")).toBeLessThan(text.indexOf("## Untitled"));
    expect(text).toContain("(2026-03-05)");
    expect(text).toContain("- one\n- two");
  });

  it("writes the mood and tags of an entry, and nothing for one without", () => {
    const text = toMarkdown(entries, "x");

    expect(text).toContain("Mood: 🙂 Good · Tags: #work #<i>x</i>");
    expect(text.match(/Mood:/g)).toHaveLength(1);
  });

  it("says 1 entry for one", () => {
    expect(toMarkdown([entries[1]], "x")).toContain("· 1 entry");
  });

  it("turns nothing an entry holds into markup in the printable page", () => {
    const html = toPrintHtml(entries, "7 Dec 2026");

    expect(html).toContain("Second day &lt;b&gt;bold&lt;/b&gt; &amp; more");
    expect(html).not.toContain("<b>bold</b>");
    expect(html).toContain("#&lt;i&gt;x&lt;/i&gt;");
    expect(html).not.toContain("<i>x</i>");
  });
});
