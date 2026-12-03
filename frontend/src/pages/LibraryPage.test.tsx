import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import * as api from "../api";
import type { DocumentInfo } from "../types";
import { LibraryPage } from "./LibraryPage";

vi.mock("../api", async (original) => ({
  ...(await original<typeof import("../api")>()),
  getDocuments: vi.fn(),
  uploadDocument: vi.fn(),
  deleteDocument: vi.fn(),
  fetchOriginal: vi.fn(),
}));

function doc(filename: string, extra: Partial<DocumentInfo> = {}): DocumentInfo {
  return { id: filename, filename, status: "ready", createdAt: "2026-11-01T10:00:00Z", ...extra };
}

beforeEach(() => {
  vi.mocked(api.getDocuments).mockResolvedValue([
    doc("report.pdf", { hasOriginal: true }),
    doc("notes.txt"),
  ]);
});

afterEach(() => {
  cleanup();
  vi.resetAllMocks();
  vi.unstubAllGlobals();
});

function open() {
  const onLogout = vi.fn();
  render(
    <MemoryRouter>
      <LibraryPage onLogout={onLogout} />
    </MemoryRouter>,
  );
  return onLogout;
}

const tab = (name: string) => fireEvent.click(screen.getByRole("tab", { name }));
const search = (value: string) => fireEvent.change(screen.getByRole("searchbox"), { target: { value } });

describe("LibraryPage", () => {
  it("lists the documents with a search box and a way back", async () => {
    open();

    expect(await screen.findByText("report.pdf")).toBeTruthy();
    expect(screen.getByText("notes.txt")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Back to chat" })).toBeTruthy();

    search("note");
    expect(screen.queryByText("report.pdf")).toBeNull();
  });

  it("explains each empty state", async () => {
    open();
    await screen.findByText("report.pdf");

    search("zzz");
    expect(screen.getByText("No documents match your search.")).toBeTruthy();
    search("");
    tab("MD");
    expect(screen.getByText("No documents here yet.")).toBeTruthy();
    tab("Image");
    expect(screen.getByText("Image upload is not supported yet.")).toBeTruthy();
  });

  it("offers Open only when the original is kept", async () => {
    open();
    await screen.findByText("report.pdf");

    expect(screen.getByRole("button", { name: "Open report.pdf" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Open notes.txt" })).toBeNull();
  });

  it("opens a PDF in a new tab as a PDF", async () => {
    const tabWindow = { location: { href: "" }, close: vi.fn(), opener: {} };
    const openSpy = vi.fn(() => tabWindow);
    vi.stubGlobal("open", openSpy);
    const made: Blob[] = [];
    URL.createObjectURL = vi.fn((blob: Blob) => (made.push(blob), "blob:one"));
    URL.revokeObjectURL = vi.fn();
    vi.mocked(api.fetchOriginal).mockResolvedValue(new Blob(["%PDF-"]));
    open();

    fireEvent.click(await screen.findByRole("button", { name: "Open report.pdf" }));

    await waitFor(() => expect(tabWindow.location.href).toBe("blob:one"));
    expect(made[0].type).toBe("application/pdf");
    expect(tabWindow.opener).toBeNull();
  });

  it("says why a file cannot be opened", async () => {
    vi.stubGlobal("open", vi.fn(() => ({ location: {}, close: vi.fn() })));
    vi.mocked(api.fetchOriginal).mockRejectedValue(new Error("The original file is not available."));
    open();

    fireEvent.click(await screen.findByRole("button", { name: "Open report.pdf" }));

    expect(await screen.findByText("The original file is not available.")).toBeTruthy();
  });

  it("asks before deleting", async () => {
    const confirm = vi.fn(() => false);
    vi.stubGlobal("confirm", confirm);
    open();

    fireEvent.click(await screen.findByRole("button", { name: "Delete notes.txt" }));
    expect(api.deleteDocument).not.toHaveBeenCalled();

    confirm.mockReturnValue(true);
    fireEvent.click(screen.getByRole("button", { name: "Delete notes.txt" }));
    await waitFor(() => expect(api.deleteDocument).toHaveBeenCalledWith("notes.txt"));
  });

  it("uploads from this page", async () => {
    vi.mocked(api.uploadDocument).mockResolvedValue(doc("new.md", { status: "pending" }));
    open();
    await screen.findByText("report.pdf");

    const file = new File(["x"], "new.md");
    fireEvent.change(screen.getByLabelText("Upload a file"), { target: { files: [file] } });

    expect(await screen.findByText("new.md")).toBeTruthy();
  });

  it("signs out when the session has ended", async () => {
    vi.mocked(api.getDocuments).mockRejectedValue(new api.UnauthorizedError());

    const onLogout = open();

    await waitFor(() => expect(onLogout).toHaveBeenCalled());
  });
});
