// What each tab of the Library shows. The list is short (the server keeps at
// most 20 documents a user), so it is filtered here.
import type { DocumentInfo } from "../types";
import { IMAGE_EXTENSIONS } from "../services/documentLimits";

export const LIBRARY_TABS = [
  { id: "recent", label: "Recent" },
  { id: "pdf", label: "PDF" },
  { id: "doc", label: "DOC" },
  { id: "txt", label: "TXT" },
  { id: "md", label: "MD" },
  { id: "image", label: "Image" },
  { id: "scanned", label: "Scanned" },
] as const;

export type LibraryTab = (typeof LIBRARY_TABS)[number]["id"];

const RECENT_COUNT = 10;

const EXTENSIONS: Partial<Record<LibraryTab, string>> = {
  pdf: ".pdf",
  doc: ".docx",
  txt: ".txt",
  md: ".md",
};

export function filterDocuments(
  documents: DocumentInfo[],
  tab: LibraryTab,
  query: string,
): DocumentInfo[] {
  const wanted = query.trim().toLowerCase();
  const extension = EXTENSIONS[tab];

  let list = [...documents].sort((a, b) => b.createdAt.localeCompare(a.createdAt));

  if (extension) list = list.filter((d) => d.filename.toLowerCase().endsWith(extension));
  if (tab === "scanned") list = list.filter((d) => d.scanned);
  if (tab === "image") {
    list = list.filter((d) => IMAGE_EXTENSIONS.some((end) => d.filename.toLowerCase().endsWith(end)));
  }

  if (wanted) return list.filter((d) => d.filename.toLowerCase().includes(wanted));

  // A search looks through everything; only the plain Recent view is cut
  return tab === "recent" ? list.slice(0, RECENT_COUNT) : list;
}
