import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import type { BudgetCardData, ChatMessage } from "../types";
import { MessageList } from "./MessageList";

beforeAll(() => {
  // jsdom has no scrolling
  Element.prototype.scrollIntoView = vi.fn();
  Element.prototype.scrollTo = vi.fn() as unknown as typeof Element.prototype.scrollTo;
});
afterEach(cleanup);

function card(list_id: string, list_name: string, sentence: string): BudgetCardData {
  return {
    list_id, list_name, checklist: true, budget: "5000", unit: "", spent: "0", planned: "60", remaining: "5000",
    over: false, skipped: 0, missing: [], converted: [],
    items: [{ id: "i-" + list_id, name: "milk", amount: "60", unit: "", done: false }],
    as_of: "2026-12-14T10:00:00+00:00", sentence,
  };
}

function message(id: string, role: "user" | "assistant", ...cards: BudgetCardData[]): ChatMessage {
  return { id, role, content: id, createdAt: "2026-12-14T10:00:00Z", cards: cards.length ? cards : undefined };
}

function list(messages: ChatMessage[], onBudgetTick = vi.fn().mockResolvedValue({ message_id: "", text: "", card: null })) {
  render(
    <MessageList
      messages={messages}
      isSending={false}
      historyStatus="ready"
      hasEarlier={false}
      loadingEarlier={false}
      onLoadEarlier={vi.fn()}
      onReload={vi.fn()}
      onRetry={vi.fn()}
      onEdit={vi.fn()}
      onRegenerate={vi.fn()}
      onProposalResolved={vi.fn()}
      onBudgetTick={onBudgetTick}
      actionsDisabled={false}
      onPrompt={vi.fn()}
    />,
  );

  return onBudgetTick;
}

describe("budget cards in a chat", () => {
  it("only the newest card of a list can be ticked; older ones are snapshots", () => {
    list([
      message("u1", "user"),
      message("a1", "assistant", card("l1", "Groceries", "Older")),
      message("u2", "user"),
      message("a2", "assistant", card("l1", "Groceries", "Newer"), card("l2", "Travel", "Other list")),
    ]);

    const groceries = screen.getAllByRole("region", { name: "Budget for Groceries" });
    const [older, newer] = groceries.map((region) => region.querySelector("input") as HTMLInputElement);

    expect(groceries).toHaveLength(2);
    expect(older.disabled).toBe(true);
    expect(newer.disabled).toBe(false);
    // Another list has its own live card
    expect((screen.getByRole("region", { name: "Budget for Travel" }).querySelector("input") as HTMLInputElement).disabled).toBe(false);
  });

  it("a tick on the live card goes to the chat's handler", () => {
    const onBudgetTick = list([message("u1", "user"), message("a1", "assistant", card("l1", "Groceries", "Now"))]);

    fireEvent.click(screen.getByRole("checkbox"));

    expect(onBudgetTick).toHaveBeenCalledWith("i-l1", true, undefined);
  });

  it("a chat with no budgets shows none", () => {
    list([message("u1", "user"), message("a1", "assistant")]);

    expect(screen.queryByRole("region", { name: /Budget for/ })).toBeNull();
  });
});
