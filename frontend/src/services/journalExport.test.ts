import { describe, expect, it, vi } from "vitest";
import type { JournalEntry } from "../types";
import { canDrawInPdf, downloadPdf, toMarkdown, toPdf, toPrintHtml } from "./journalExport";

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

// A one-pixel PNG: the browser's emoji pictures are not made in a test
const ONE_PIXEL = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==";
const PICTURE = () => ONE_PIXEL;
const NO_PICTURE = () => null;

const latin = (more: Partial<JournalEntry> = {}): JournalEntry => ({
  id: "x", title: "Caf" + String.fromCharCode(233), content: "It" + String.fromCharCode(8217) + "s fine", entryDate: "2026-03-05", ...more,
});

describe("journal PDF export", () => {
  it("says whether a PDF file can draw the words", () => {
    expect(canDrawInPdf([latin()])).toBe(true);
    expect(canDrawInPdf(entries)).toBe(true);
    expect(canDrawInPdf([latin({ title: String.fromCodePoint(0x928, 0x92e, 0x938, 0x94d, 0x924, 0x947) })], PICTURE)).toBe(false);
    expect(canDrawInPdf([latin({ tags: [String.fromCodePoint(0x928, 0x92e)] })], PICTURE)).toBe(false);
    expect(canDrawInPdf([latin({ content: "Copyright " + String.fromCharCode(169) })], NO_PICTURE)).toBe(true);
    expect(canDrawInPdf([])).toBe(true);
  });

  it("draws an emoji as a picture when the browser can make one, and not otherwise", () => {
    const smile = latin({ content: "Hello " + String.fromCodePoint(0x1f600) });

    expect(canDrawInPdf([smile], PICTURE)).toBe(true);
    expect(canDrawInPdf([smile], NO_PICTURE)).toBe(false);
  });

  it("asks for each different emoji once, whole: a family, a flag, a heart, a keycap", async () => {
    const family = String.fromCodePoint(0x1f468, 0x200d, 0x1f469, 0x200d, 0x1f467);
    const flag = String.fromCodePoint(0x1f1f3, 0x1f1f5);
    const heart = String.fromCodePoint(0x2764, 0xfe0f);
    const keycap = "1" + String.fromCodePoint(0xfe0f, 0x20e3);
    const asked: string[] = [];
    const picture = (emoji: string) => (asked.push(emoji), ONE_PIXEL);
    const entry = latin({ content: `Day one ${family} ${flag} ${heart} ${keycap} ${heart} again` });

    expect(canDrawInPdf([entry], picture)).toBe(true);
    asked.length = 0;
    const bytes = await toPdf([entry], "x", picture);

    expect(new Set(asked)).toEqual(new Set([family, flag, heart, keycap]));
    expect(new TextDecoder("latin1").decode(bytes.slice(0, 5))).toBe("%PDF-");
  });

  it("writes emoji into a long text that wraps over several pages", async () => {
    const smile = String.fromCodePoint(0x1f600);
    const text = ("good day " + smile + " and then ").repeat(600) + "x".repeat(300);
    const plain = await toPdf([latin({ content: "short" })], "x", PICTURE);
    const bytes = await toPdf([latin({ content: text })], "x", PICTURE);

    expect(bytes.length).toBeGreaterThan(plain.length);
  });

  it("writes a real PDF file", async () => {
    const bytes = await toPdf(entries, "7 Dec 2026");
    const head = new TextDecoder("latin1").decode(bytes.slice(0, 8));
    const tail = new TextDecoder("latin1").decode(bytes.slice(-8));

    expect(head.startsWith("%PDF-")).toBe(true);
    expect(tail).toContain("%%EOF");
  });

  it("copes with carriage returns, tabs, an empty title and a very long entry", async () => {
    const short = await toPdf([latin()], "x");
    const long = await toPdf([latin({ title: "", content: ("line one" + String.fromCharCode(13, 10) + "a" + String.fromCharCode(9) + "b ").repeat(400) })], "x");

    expect(long.length).toBeGreaterThan(short.length);
  });

  it("downloads it as a file with the name given", () => {
    const made: Blob[] = [];
    URL.createObjectURL = vi.fn<(blob: Blob | MediaSource) => string>((blob) => {
      made.push(blob as Blob);
      return "blob:x";
    });
    URL.revokeObjectURL = vi.fn<(url: string) => void>();
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
    const append = vi.spyOn(document.body, "appendChild");

    downloadPdf("journal-2026-03-06.pdf", new Uint8Array([37, 80, 68, 70]));

    const link = append.mock.calls[0][0] as HTMLAnchorElement;
    expect(link.download).toBe("journal-2026-03-06.pdf");
    expect(click).toHaveBeenCalledTimes(1);
    expect(made[0].type).toBe("application/pdf");
    click.mockRestore();
    append.mockRestore();
  });
});
