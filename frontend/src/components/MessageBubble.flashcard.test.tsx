import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as api from "../api";
import type { ChatMessage, RetrievedMessage } from "../types";
import { MessageBubble } from "./MessageBubble";

vi.mock("../api", async (original) => ({
  ...(await original<typeof import("../api")>()),
  createCard: vi.fn(),
}));
vi.mock("../services/localDay", () => ({ localToday: () => "2026-12-24" }));

afterEach(() => {
  cleanup();
  vi.resetAllMocks();
});

const onAuthError = vi.fn();
const DOCUMENT: RetrievedMessage = { id: "p1", payload: { document_id: "d1", filename: "Notes.pdf", content: "Water moves." } };
const WEB: RetrievedMessage = {
  id: "w1", payload: { filename: "site.example", url: "https://site.example/a", source_kind: "web", section_title: "A page" },
};

function show(extra: Partial<ChatMessage> = {}, props: { question?: string; disabled?: boolean } = {}) {
  const message = { id: "m1", role: "assistant", content: "Water moves [C1].", createdAt: "2026-12-24T10:00:00Z", ...extra } as ChatMessage;
  render(
    <MemoryRouter>
      <MessageBubble
        message={message}
        question={"question" in props ? props.question : "What is osmosis?"}
        onRetry={vi.fn()} onEdit={() => true} onRegenerate={vi.fn()} onAuthError={onAuthError}
        actionsDisabled={props.disabled ?? false} canRegenerate
      />
    </MemoryRouter>,
  );
}

const keep = () => screen.queryByRole("button", { name: "Save as flashcard" }) as HTMLButtonElement | null;
const save = () => fireEvent.click(screen.getByRole("button", { name: "Save card" }));

describe("keeping a chat answer as a flashcard", () => {
  it("fills the form with the question and the answer without labels, and says it is saved", async () => {
    vi.mocked(api.createCard).mockResolvedValue(true);
    show({ context: [DOCUMENT] });
    fireEvent.click(keep()!);
    save();

    expect(await screen.findByText(/Saved as a flashcard/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Open Study" }).getAttribute("href")).toBe("/study");
    expect(vi.mocked(api.createCard).mock.calls).toEqual([
      [{ question: "What is osmosis?", answer: "Water moves.", topic: "", origin: "own" }, "2026-12-24"],
    ]);
  });

  it.each([
    ["cites the web", { context: [WEB] }, "web"],
    ["cites a document and the web", { content: "One [C1]. Two [C2].", context: [DOCUMENT, WEB] }, "web"],
    ["has sources but cites none", { content: "Water moves.", context: [DOCUMENT] }, "ai"],
    ["has no source", { content: "Water moves.", context: [] }, "ai"],
  ] as const)("an answer that %s is marked", async (_name, extra, origin) => {
    vi.mocked(api.createCard).mockResolvedValue(true);
    show(extra as unknown as Partial<ChatMessage>);
    fireEvent.click(keep()!);
    save();

    await waitFor(() => expect(vi.mocked(api.createCard).mock.calls[0][0].origin).toBe(origin));
  });

  it("says at once when the answer is too long for a card", () => {
    show({ content: "a".repeat(1600) });
    fireEvent.click(keep()!);

    expect(screen.getByRole("alert").textContent).toMatch(/Shorten the answer to 1500 characters \(it has 1600\)/);
  });

  it("is not offered without a question, for a forgotten answer, a budget card or a proposal", () => {
    show({}, { question: undefined });
    show({ forgotten: true });
    show({ cards: [] as never[], proposal: { id: "p", items: [] } as never });

    expect(keep()).toBeNull();
  });

  it("waits while an answer is being written", () => {
    show({}, { disabled: true });

    expect(keep()!.disabled).toBe(true);
  });

  it("logs out when the login has ended", async () => {
    vi.mocked(api.createCard).mockRejectedValue(new api.UnauthorizedError());
    show();
    fireEvent.click(keep()!);
    save();

    await waitFor(() => expect(onAuthError).toHaveBeenCalled());
  });
});
