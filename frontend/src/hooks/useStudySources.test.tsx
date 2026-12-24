import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "../api";
import type { DocumentInfo } from "../types";
import { useStudySources } from "./useStudySources";

vi.mock("../api", async (original) => ({
  ...(await original<typeof import("../api")>()),
  getDocuments: vi.fn(),
  uploadDocument: vi.fn(),
}));

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.resetAllMocks();
});

const doc = (id: string, status = "ready") =>
  ({ id, filename: id + ".pdf", status, createdAt: "2026-12-01T10:00:00Z" }) as DocumentInfo;

function start(address: string, documents: DocumentInfo[]) {
  vi.mocked(api.getDocuments).mockResolvedValue(documents);
  const wrapper = ({ children }: { children: ReactNode }) => <MemoryRouter initialEntries={[address]}>{children}</MemoryRouter>;
  return renderHook(() => ({ ...useStudySources(), search: useLocation().search }), { wrapper });
}

describe("useStudySources", () => {
  it("ticks the documents named in the address that are ready, and ignores the rest", async () => {
    const { result } = start("/study?docs=a,b,gone,busy", [doc("a"), doc("b"), doc("c"), doc("busy", "processing")]);

    await waitFor(() => expect(result.current.chosen).toEqual(["a", "b"]));
  });

  it("writes the choice to the address", async () => {
    const { result } = start("/study", [doc("a"), doc("b")]);
    await waitFor(() => expect(result.current.documents).toHaveLength(2));

    act(() => result.current.toggle("b"));
    expect(result.current.chosen).toEqual(["b"]);
    expect(result.current.search).toBe("?docs=b");

    act(() => result.current.toggle("b"));
    expect(result.current.chosen).toEqual([]);
    expect(result.current.search).toBe("");
  });

  it("does not tick a sixth document", async () => {
    const ids = ["a", "b", "c", "d", "e", "f"];
    const { result } = start("/study?docs=" + ids.join(","), ids.map((id) => doc(id)));
    await waitFor(() => expect(result.current.chosen).toEqual(["a", "b", "c", "d", "e"]));

    expect(result.current.full).toBe(true);
    act(() => result.current.toggle("f"));
    expect(result.current.chosen).not.toContain("f");
  });

  it("ticks an uploaded file once it is ready", async () => {
    const { result } = start("/study?docs=a", [doc("a")]);
    await waitFor(() => expect(result.current.chosen).toEqual(["a"]));

    vi.mocked(api.uploadDocument).mockResolvedValue(doc("new", "pending"));
    await act(() => result.current.upload(new File(["text"], "new.txt")));
    expect(result.current.chosen).toEqual(["a"]);

    vi.mocked(api.getDocuments).mockResolvedValue([doc("a"), doc("new")]);
    await act(() => result.current.refresh());
    expect(result.current.chosen).toEqual(["a", "new"]);
  });

  it("does not tick an uploaded file when five are ticked already", async () => {
    const ids = ["a", "b", "c", "d", "e"];
    const { result } = start("/study?docs=" + ids.join(","), ids.map((id) => doc(id)));
    await waitFor(() => expect(result.current.full).toBe(true));

    vi.mocked(api.uploadDocument).mockResolvedValue(doc("new"));
    await act(() => result.current.upload(new File(["text"], "new.txt")));

    expect(result.current.documents.map((d) => d.id)).toContain("new");
    expect(result.current.chosen).toEqual(ids);
  });
});
