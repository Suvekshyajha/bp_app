// Download the whole journal. The entries are fetched one by one with the
// ordinary endpoints (the list carries full text only for very short lists),
// then written as Markdown or printed to PDF in the browser. Nothing is sent
// anywhere else.

import { UnauthorizedError, getJournal, getJournalEntry } from "../api";
import type { JournalEntry } from "../types";
import { readableDate } from "./journalText";
import { moodFor } from "./journalStats";

export { canDrawInPdf, toPdf } from "./pdfJournal";

const ALL = 1000; // the most entries a user can keep
const SIMULTANEOUS = 4;
const TRIES = 3;
const PAUSE_MS = 3000;

export type ExportProgress = (done: number, total: number) => void;

const wait = (ms: number) => new Promise<void>((resolve) => window.setTimeout(resolve, ms));

async function fetchWithRetry(id: string): Promise<JournalEntry> {
  for (let attempt = 1; ; attempt += 1) {
    try {
      return await getJournalEntry(id);
    } catch (failure) {
      // A signed-out user, or the last try: stop. Anything else (a busy
      // server, the request limit) is tried again after a pause.
      if (failure instanceof UnauthorizedError || attempt >= TRIES) throw failure;
      await wait(PAUSE_MS * attempt);
    }
  }
}

// Every entry in full, or every entry of one space, oldest first
export async function fetchAllEntries(onProgress?: ExportProgress, spaceId?: string | null): Promise<JournalEntry[]> {
  const list = await getJournal({ limit: ALL, ...(spaceId ? { spaceId } : {}) });
  const ids = list.items.map((item) => item.id);
  const entries: JournalEntry[] = new Array(ids.length);
  let next = 0;
  let done = 0;
  onProgress?.(0, ids.length);

  const worker = async () => {
    while (next < ids.length) {
      const at = next++;
      entries[at] = await fetchWithRetry(ids[at]);
      onProgress?.(++done, ids.length);
    }
  };

  await Promise.all(Array.from({ length: Math.min(SIMULTANEOUS, ids.length) }, worker));

  return oldestFirst(entries);
}

function oldestFirst(entries: JournalEntry[]): JournalEntry[] {
  return [...entries].sort((a, b) => a.entryDate.localeCompare(b.entryDate));
}

// "Mood: 🙂 Good · Tags: #work #home", or nothing when the entry has neither
function feelings(entry: JournalEntry): string {
  const mood = moodFor(entry.mood);
  const parts = [
    ...(mood ? [`Mood: ${mood.emoji} ${mood.label}`] : []),
    ...(entry.tags?.length ? ["Tags: " + entry.tags.map((tag) => "#" + tag).join(" ")] : []),
  ];
  return parts.join(" · ");
}

export function toMarkdown(entries: JournalEntry[], exportedOn: string): string {
  const count = entries.length === 1 ? "1 entry" : entries.length + " entries";
  const parts = [`# Journal\n\nExported ${exportedOn} · ${count}`];

  for (const entry of oldestFirst(entries)) {
    const title = entry.title.trim() || "Untitled";
    const extra = feelings(entry);
    parts.push(
      `## ${title}

*${readableDate(entry.entryDate)}* (${entry.entryDate})` +
        (extra ? `

${extra}` : "") + `

${entry.content.trim()}`,
    );
  }

  return parts.join("\n\n---\n\n") + "\n";
}

const escapeHtml = (text: string) =>
  text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

// A plain page for the browser's print dialog ("Save as PDF"). Text is only
// ever escaped text: nothing an entry holds can become markup.
export function toPrintHtml(entries: JournalEntry[], exportedOn: string): string {
  const body = oldestFirst(entries)
    .map(
      (entry) =>
        `<article><h2>${escapeHtml(entry.title.trim() || "Untitled")}</h2>` +
        `<time>${escapeHtml(readableDate(entry.entryDate))}</time>` +
        (feelings(entry) ? `<small>${escapeHtml(feelings(entry))}</small>` : "") +
        `<p>${escapeHtml(entry.content.trim())}</p></article>`,
    )
    .join("");

  return (
    `<!doctype html><html><head><meta charset="utf-8"><title>Journal</title><style>` +
    `body{font:14px/1.6 Georgia,serif;margin:32px;color:#111}h1{font-size:24px}` +
    `article{break-inside:avoid;margin:0 0 28px;padding-top:18px;border-top:1px solid #ccc}` +
    `h2{font-size:17px;margin:0}time,small{color:#666;font-size:12px}small{display:block}p{white-space:pre-wrap;margin:8px 0 0}` +
    `</style></head><body><h1>Journal</h1><small>Exported ${escapeHtml(exportedOn)}</small>${body}</body></html>`
  );
}

function save(filename: string, blob: Blob): void {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

export function downloadText(filename: string, text: string): void {
  save(filename, new Blob([text], { type: "text/markdown;charset=utf-8" }));
}

export function downloadZip(filename: string, file: Blob): void {
  save(filename, file);
}

export function downloadPdf(filename: string, bytes: Uint8Array): void {
  save(filename, new Blob([bytes as BlobPart], { type: "application/pdf" }));
}

// Prints in a hidden frame, which a popup blocker does not stop
export function printHtml(html: string): void {
  const frame = document.createElement("iframe");
  frame.setAttribute("aria-hidden", "true");
  frame.style.cssText = "position:fixed;right:0;bottom:0;width:0;height:0;border:0";
  frame.srcdoc = html;
  frame.onload = () => {
    frame.contentWindow?.focus();
    frame.contentWindow?.print();
    window.setTimeout(() => frame.remove(), 60_000);
  };
  document.body.appendChild(frame);
}
