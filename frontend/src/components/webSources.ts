// Web sources under an answer. Their addresses come from outside the app, so a
// link is made only from a plain http(s) address.
import type { RetrievedMessage, RetrievedPayload } from "../types";
import { citationOrder, documentSources } from "./citations";

export function safeLink(url: string | undefined): string | null {
  if (!url || !/^https?:\/\//i.test(url)) return null;

  try {
    const parsed = new URL(url);
    return parsed.username || parsed.password ? null : parsed.href;
  } catch {
    return null;
  }
}

export interface WebSource {
  number: number | null; // as the reader sees it; null = not cited
  source: RetrievedPayload;
}

// Cited ones first, in the order of their numbers
export function webSources(content: string, context: RetrievedMessage[] = []): WebSource[] {
  const sources = documentSources(context);
  const shown = citationOrder(content, sources.length);

  return sources
    .map((item, index) => ({ number: shown.get(index + 1) ?? null, source: item.payload ?? {} }))
    .filter((item) => item.source.source_kind === "web")
    .sort((a, b) => (a.number ?? Infinity) - (b.number ?? Infinity));
}
