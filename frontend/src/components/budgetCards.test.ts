import { describe, expect, it } from "vitest";
import type { BudgetCardData, ChatMessage } from "../types";
import { budgetAlert, formatAmount, hasNoPrice, mergeCard, mergeCards, newestCardMessages } from "./budgetCards";

function card(list_id: string, sentence = "s"): BudgetCardData {
  return {
    list_id, list_name: list_id, checklist: false, budget: "100", unit: "", spent: "0", planned: "0",
    remaining: "100", over: false, skipped: 0, missing: [], converted: [], items: [],
    as_of: "2026-12-14T10:00:00+00:00", sentence,
  };
}

function message(id: string, ...cards: BudgetCardData[]): ChatMessage {
  return { id, role: "assistant", content: "", createdAt: "2026-12-14T10:00:00Z", cards: cards.length ? cards : undefined };
}

describe("mergeCard", () => {
  it("adds a card and replaces the one for the same list", () => {
    const first = mergeCard(undefined, card("a", "one"));
    const second = mergeCard(first, card("b"));
    const third = mergeCard(second, card("a", "two"));

    expect(third.map((c) => [c.list_id, c.sentence])).toEqual([["b", "s"], ["a", "two"]]);
  });

  it("keeps at most five, the newest", () => {
    const many = ["a", "b", "c", "d", "e", "f", "g"].reduce<BudgetCardData[] | undefined>((all, id) => mergeCard(all, card(id)), undefined);

    expect(many!.map((c) => c.list_id)).toEqual(["c", "d", "e", "f", "g"]);
  });

  it("merges several, and gives nothing when there is nothing", () => {
    expect(mergeCards(undefined, [card("a"), card("b")])!.map((c) => c.list_id)).toEqual(["a", "b"]);
    expect(mergeCards(undefined, [])).toBeUndefined();
  });
});

describe("newestCardMessages", () => {
  it("names the newest message with a card, for each list", () => {
    const messages = [message("m1", card("a")), message("m2"), message("m3", card("a"), card("b")), message("m4", card("b"))];

    expect([...newestCardMessages(messages)]).toEqual([["a", "m3"], ["b", "m4"]]);
  });

  it("is empty when no message has a card", () => {
    expect(newestCardMessages([message("m1")]).size).toBe(0);
  });
});

describe("amounts", () => {
  it("shows thousands separators and leaves other text alone", () => {
    expect(formatAmount("5000")).toBe("5,000");
    expect(formatAmount("1250.5")).toBe("1,250.5");
    expect(formatAmount("0")).toBe("0");
    expect(formatAmount("")).toBe("");
    expect(formatAmount("abc")).toBe("abc");
  });

  it("an item with no price is 0, negative or not a number", () => {
    expect(hasNoPrice("0")).toBe(true);
    expect(hasNoPrice("-3")).toBe(true);
    expect(hasNoPrice("abc")).toBe(true);
    expect(hasNoPrice("60")).toBe(false);
    expect(hasNoPrice("0.5")).toBe(false);
  });
});

describe("budgetAlert", () => {
  const base = { ...card("a"), budget: "100", unit: "Rs" };

  it("says nothing while the budget holds", () => {
    expect(budgetAlert({ ...base, spent: "40", remaining: "60" })).toBeNull();
  });

  it("says how far over the budget a list is", () => {
    expect(budgetAlert({ ...base, spent: "150", remaining: "-50", over: true })).toEqual({ kind: "over", text: "Over budget by 50 Rs" });
  });

  it("warns when the items still to buy would pass the budget", () => {
    expect(budgetAlert({ ...base, checklist: true, spent: "20", planned: "150", remaining: "80" }))
      .toEqual({ kind: "planned", text: "The items still to buy would go over budget by 70 Rs" });
  });

  it("does not warn about planned items on a list that is not a checklist, or when they fit", () => {
    expect(budgetAlert({ ...base, checklist: false, spent: "0", planned: "500", remaining: "100" })).toBeNull();
    expect(budgetAlert({ ...base, checklist: true, spent: "20", planned: "80", remaining: "80" })).toBeNull();
  });
});
