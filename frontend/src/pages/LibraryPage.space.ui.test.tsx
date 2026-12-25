import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import * as api from "../api";
import { SpaceProvider } from "../components/SpaceProvider";
import type { DocumentInfo } from "../types";
import { LibraryPage } from "./LibraryPage";

vi.mock("../api", async (original) => ({
  ...(await original<typeof import("../api")>()),
  getSpaces: vi.fn(), getDocuments: vi.fn(), uploadDocument: vi.fn(), moveDocument: vi.fn(),
}));

const MB = 1024 * 1024;
const doc = (filename: string, spaceId: string | null): DocumentInfo => ({
  id: filename, filename, status: "ready", createdAt: "2026-11-01T10:00:00Z", sizeBytes: 10 * MB, spaceId,
});

async function open(active?: string) {
  if (active) localStorage.setItem("activeSpace.u1", active);
  render(
    <MemoryRouter>
      <SpaceProvider userId="u1" onAuthError={vi.fn()}><LibraryPage onLogout={vi.fn()} /></SpaceProvider>
    </MemoryRouter>,
  );
  await screen.findByText("exam.pdf");
}

const upload = (name: string) =>
  fireEvent.change(screen.getByLabelText("Upload a file"), { target: { files: [new File(["x"], name)] } });

beforeEach(() => {
  localStorage.clear();
  vi.mocked(api.getSpaces).mockResolvedValue([{ id: "s1", name: "Exams" }, { id: "s2", name: "Home" }]);
  vi.mocked(api.getDocuments).mockResolvedValue([doc("exam.pdf", "s1"), doc("bill.pdf", "s2"), doc("loose.pdf", null)]);
});

afterEach(cleanup);

describe("the Library in a space", () => {
  it("shows that space's documents, and all of them on All spaces", async () => {
    await open("s1");
    expect(screen.queryByText("bill.pdf")).toBeNull();
    expect(screen.queryByText("loose.pdf")).toBeNull();

    fireEvent.change(screen.getByRole("combobox", { name: "Space" }), { target: { value: "" } });
    expect(await screen.findByText("bill.pdf")).toBeTruthy();
    expect(screen.getByText("loose.pdf")).toBeTruthy();
  });

  it("still counts every document in the storage used", async () => {
    await open("s1");

    expect(screen.getByRole("progressbar", { name: "Space used" }).getAttribute("aria-valuenow")).toBe("30");
  });

  it("uploads into the active space, and into none on All spaces", async () => {
    vi.mocked(api.uploadDocument).mockImplementation(async (file, _progress, spaceId) => doc(file.name, spaceId ?? null));
    await open("s1");
    upload("new.txt");
    expect(await screen.findByText("new.txt")).toBeTruthy();
    expect(vi.mocked(api.uploadDocument).mock.calls[0][2]).toBe("s1");

    fireEvent.change(screen.getByRole("combobox", { name: "Space" }), { target: { value: "" } });
    upload("other.txt");
    await screen.findByText("other.txt");
    expect(vi.mocked(api.uploadDocument).mock.calls[1][2] ?? null).toBeNull();
  });

  it("says so when the file was already in the library outside this space", async () => {
    vi.mocked(api.uploadDocument).mockResolvedValue(doc("bill.pdf", "s2"));
    await open("s1");
    upload("bill.pdf");

    expect((await screen.findByRole("alert")).textContent).toContain("already in your library, outside this space");
  });

  it("takes a moved document off the space's list", async () => {
    vi.mocked(api.moveDocument).mockResolvedValue();
    await open("s1");
    fireEvent.change(screen.getByRole("combobox", { name: "Move exam.pdf to a space" }), { target: { value: "s2" } });

    await waitFor(() => expect(screen.queryByText("exam.pdf")).toBeNull());
    expect(api.moveDocument).toHaveBeenCalledWith("exam.pdf", "s2");
  });

  it("keeps the document and says so when the move failed", async () => {
    vi.mocked(api.moveDocument).mockRejectedValue(new Error("HTTP 503"));
    await open("s1");
    fireEvent.change(screen.getByRole("combobox", { name: "Move exam.pdf to a space" }), { target: { value: "s2" } });

    expect((await screen.findByRole("alert")).textContent).toContain("could not be moved");
    expect(screen.getByText("exam.pdf")).toBeTruthy();
  });
});
