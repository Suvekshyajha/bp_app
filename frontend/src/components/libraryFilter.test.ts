import { describe, expect, it } from "vitest";
import type { DocumentInfo } from "../types";
import { LIBRARY_TABS, filterDocuments } from "./libraryFilter";

function doc(filename: string, day: number, extra: Partial<DocumentInfo> = {}): DocumentInfo {
  const createdAt = `2026-11-${String(day).padStart(2, "0")}T10:00:00Z`;
  return { id: filename, filename, status: "ready", createdAt, ...extra };
}

const names = (list: DocumentInfo[]) => list.map((d) => d.filename);
const ALL = [doc("A.PDF", 1), doc("b.docx", 2), doc("c.txt", 3), doc("d.md", 4, { scanned: true })];

describe("filterDocuments", () => {
  it("has the tabs in order", () => {
    expect(LIBRARY_TABS.map((t) => t.label)).toEqual(["Recent", "PDF", "DOC", "TXT", "MD", "Image", "Scanned"]);
  });

  it.each([
    ["pdf", ["A.PDF"]],
    ["doc", ["b.docx"]],
    ["txt", ["c.txt"]],
    ["md", ["d.md"]],
    ["scanned", ["d.md"]],
    ["image", []],
  ] as const)("%s tab", (tab, expected) => {
    expect(names(filterDocuments(ALL, tab, ""))).toEqual(expected);
  });

  it("recent is the 10 newest, newest first", () => {
    const many = Array.from({ length: 12 }, (_, i) => doc(`f${i + 1}.txt`, i + 1));

    const recent = names(filterDocuments(many, "recent", ""));

    expect(recent).toHaveLength(10);
    expect(recent[0]).toBe("f12.txt");
    expect(recent[9]).toBe("f3.txt");
  });

  it("searches names within the tab, ignoring case", () => {
    expect(names(filterDocuments(ALL, "pdf", " a.p "))).toEqual(["A.PDF"]);
    expect(names(filterDocuments(ALL, "pdf", "b"))).toEqual([]);
  });

  it("searching recent finds older documents too", () => {
    const many = Array.from({ length: 12 }, (_, i) => doc(`f${i + 1}.txt`, i + 1));

    expect(names(filterDocuments(many, "recent", "f1.txt"))).toEqual(["f1.txt"]);
  });
});
