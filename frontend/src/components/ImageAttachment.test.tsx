// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import * as api from "../api";
import type { ChatMessage } from "../types";
import { MessageBubble } from "./MessageBubble";

beforeEach(() => {
  URL.createObjectURL = vi.fn(() => "blob:picture");
  URL.revokeObjectURL = vi.fn();
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function show(filename: string) {
  const message: ChatMessage = {
    id: "q1", role: "user", content: "what is this", createdAt: "2026-12-03T10:00:00Z",
    attachments: [{ document_id: "d1", filename }],
  };
  return render(
    <MessageBubble message={message} onRetry={() => {}} onEdit={() => true}
      onRegenerate={() => {}} actionsDisabled={false} canRegenerate={false} />,
  );
}

describe("attached pictures", () => {
  it("shows the picture on the question, and lets it be enlarged", async () => {
    const fetched = vi.spyOn(api, "fetchOriginal").mockResolvedValue(new Blob(["x"], { type: "text/html" }));
    const view = show("Photo.JPG");

    const image = await screen.findByRole("img", { name: "Photo.JPG" });
    expect(image.getAttribute("src")).toBe("blob:picture");
    expect(fetched).toHaveBeenCalledWith("d1");
    // always handed to the browser as a picture, whatever the server called it
    expect(vi.mocked(URL.createObjectURL).mock.calls[0][0]).toHaveProperty("type", "image/jpeg");

    const open = screen.getByRole("button", { name: "Enlarge Photo.JPG" });
    expect(open.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(open);
    expect(screen.getByRole("button", { name: "Shrink Photo.JPG" }).getAttribute("aria-expanded")).toBe("true");

    view.unmount();
    expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:picture");
  });

  it("keeps the file chip when the picture cannot be loaded", async () => {
    const fetched = vi.spyOn(api, "fetchOriginal").mockRejectedValue(new Error("gone"));
    show("a.png");
    await waitFor(() => expect(fetched).toHaveBeenCalled());
    expect(screen.queryByRole("img")).toBeNull();
    expect(screen.getByText("a.png")).toBeTruthy();
  });

  it("fetches nothing for other files", () => {
    const fetched = vi.spyOn(api, "fetchOriginal");
    show("report.pdf");
    expect(fetched).not.toHaveBeenCalled();
    expect(screen.getByText("report.pdf")).toBeTruthy();
  });
});
