import { describe, expect, it } from "vitest";
import type { JournalEntry } from "../types";
import { toMarkdown, toPrintHtml } from "./journalExport";

const entries: JournalEntry[] = [
  { id: "b", title: "", content: "Second day <b>bold</b> & more", entryDate: "2026-03-06" },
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

  it("says 1 entry for one", () => {
    expect(toMarkdown([entries[1]], "x")).toContain("· 1 entry");
  });

  it("turns nothing an entry holds into markup in the printable page", () => {
    const html = toPrintHtml(entries, "7 Dec 2026");

    expect(html).toContain("Second day &lt;b&gt;bold&lt;/b&gt; &amp; more");
    expect(html).not.toContain("<b>bold</b>");
  });
});
