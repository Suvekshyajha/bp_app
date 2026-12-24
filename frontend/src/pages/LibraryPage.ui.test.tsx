import { cleanup, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "../api";
import type { DocumentInfo } from "../types";
import { LibraryPage } from "./LibraryPage";

vi.mock("../api", async (original) => ({
  ...(await original<typeof import("../api")>()),
  getDocuments: vi.fn(),
}));

afterEach(() => {
  cleanup();
  vi.resetAllMocks();
});

function doc(filename: string, extra: Partial<DocumentInfo> = {}): DocumentInfo {
  return { id: filename, filename, status: "ready", createdAt: "2026-11-01T10:00:00Z", ...extra };
}

function open(documents: DocumentInfo[]) {
  vi.mocked(api.getDocuments).mockResolvedValue(documents);
  render(
    <MemoryRouter>
      <LibraryPage onLogout={vi.fn()} />
    </MemoryRouter>,
  );
}

describe("the Library layout", () => {
  it("counts the documents on each tab", async () => {
    open([doc("a.pdf"), doc("b.pdf", { scanned: true }), doc("c.md")]);
    await screen.findByText("a.pdf");

    const count = (name: string) => within(screen.getByRole("tab", { name })).getByTestId("count").textContent;
    expect([count("Recent"), count("PDF"), count("MD"), count("Scanned"), count("TXT")]).toEqual(["3", "2", "1", "1", "0"]);
  });

  it("offers flashcards for a ready document only, and opens Study with it ticked", async () => {
    open([doc("a.pdf"), doc("b.pdf", { status: "processing" }), doc("c.pdf", { status: "failed" })]);
    await screen.findByText("a.pdf");

    const links = screen.getAllByRole("link", { name: /Make flashcards from/ });
    expect(links.map((link) => link.getAttribute("href"))).toEqual(["/study?docs=a.pdf#make"]);
  });

  it("shows the space used as a bar", async () => {
    open([doc("a.pdf", { sizeBytes: 25 * 1024 * 1024 })]);
    await screen.findByText("a.pdf");

    expect(screen.getByRole("progressbar", { name: "Space used" }).getAttribute("aria-valuenow")).toBe("25");
  });

  it("shows a file of a few KB in the space used", async () => {
    open([doc("a.txt", { sizeBytes: 3 * 1024 })]);
    await screen.findByText("a.txt");

    const bar = screen.getByRole("progressbar", { name: "Space used" });
    expect(bar.getAttribute("aria-valuetext")).toBe("3 KB of 100 MB used");
    expect((bar.firstElementChild as HTMLElement).style.width).toBe("2%");
  });

  it("leaves the bar empty when nothing is stored", async () => {
    open([]);
    await screen.findByRole("button", { name: "Upload your first document" });

    const bar = screen.getByRole("progressbar", { name: "Space used" });
    expect(bar.getAttribute("aria-valuetext")).toBe("0 MB of 100 MB used");
    expect((bar.firstElementChild as HTMLElement).style.width).toBe("0%");
  });

  it("offers an upload when there is nothing yet", async () => {
    open([]);

    expect(await screen.findByRole("button", { name: "Upload your first document" })).toBeTruthy();
  });

  it("shows a status only while a document is not ready", async () => {
    open([doc("a.pdf"), doc("b.pdf", { status: "processing" })]);
    await screen.findByText("a.pdf");

    expect(screen.queryByText("Ready")).toBeNull();
    expect(screen.getByText("Processing")).toBeTruthy();
  });
});

describe("skipped scanned pages in the Library", () => {
  it("says how many pages were not read", async () => {
    open([doc("a.pdf", { scanned: true, skippedPages: 4 }), doc("b.pdf", { scanned: true, skippedPages: 1 })]);
    await screen.findByText("a.pdf");

    expect(screen.getByText("4 scanned pages were not read")).toBeTruthy();
    expect(screen.getByText("1 scanned page was not read")).toBeTruthy();
  });
});
