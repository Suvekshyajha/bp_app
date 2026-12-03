import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { DocumentPanel } from "../components/DocumentPanel";
import { checkFile } from "./documentLimits";

afterEach(cleanup);

const MB = 1024 * 1024;

describe("limits", () => {
  it.each([
    ["a.pdf", 10, "PDF"],
    ["a.docx", 5, "DOCX"],
    ["a.txt", 2, "TXT"],
    ["a.MD", 2, "MD"],
  ])("%s may be at most %i MB", (name, limit, type) => {
    expect(checkFile({ name, size: limit * MB })).toBeNull();
    expect(checkFile({ name, size: limit * MB + 1 })).toBe(`${type} files can be at most ${limit} MB.`);
  });

  it("refuses a file that would pass the total", () => {
    expect(checkFile({ name: "a.txt", size: MB }, 99 * MB)).toBeNull();
    expect(checkFile({ name: "a.txt", size: MB + 1 }, 99 * MB)).toBe(
      "Not enough space: you can keep at most 100 MB. Delete a document first.",
    );
  });

  it("the panel shows the space used", () => {
    render(
      <DocumentPanel
        documents={[
          { id: "a", filename: "a.pdf", status: "ready", createdAt: "2026-12-01T00:00:00Z", sizeBytes: 3 * MB },
        ]}
        status="ready"
        selectedIds={[]}
        uploading={false}
        error={null}
        onToggle={vi.fn()}
        onUpload={vi.fn()}
        onRemove={vi.fn()}
        onDismissError={vi.fn()}
        onReload={vi.fn()}
      />,
    );

    expect(screen.getByText("3.0 of 100 MB used")).toBeTruthy();
  });
});
