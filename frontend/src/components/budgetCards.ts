import type { BudgetCardData, ChatMessage } from "../types";

// A message keeps at most this many cards (the server keeps the same number)
const MAX_CARDS = 5;

// Put a card on a message's cards. A card for a list the message already shows replaces it.
export function mergeCard(cards: BudgetCardData[] | undefined, card: BudgetCardData): BudgetCardData[] {
  return [...(cards ?? []).filter((c) => c.list_id !== card.list_id), card].slice(-MAX_CARDS);
}

export function mergeCards(cards: BudgetCardData[] | undefined, more: BudgetCardData[]): BudgetCardData[] | undefined {
  const all = more.reduce(mergeCard, cards);

  return all && all.length > 0 ? all : undefined;
}

// For each list, the message whose card is the newest in this chat. That card is
// the live one; the older cards of the same list are snapshots.
export function newestCardMessages(messages: ChatMessage[]): Map<string, string> {
  const newest = new Map<string, string>();

  for (const message of messages) {
    for (const card of message.cards ?? []) newest.set(card.list_id, message.id);
  }

  return newest;
}

// "1250.5" -> "1,250.5", and text that is not a number is returned as it is
export function formatAmount(value: string): string {
  const number = Number(value);

  return value.trim() !== "" && Number.isFinite(number) ? number.toLocaleString("en-US", { maximumFractionDigits: 2 }) : value;
}

// An item with no price yet (0), which needs one to be ticked
export function hasNoPrice(amount: string): boolean {
  const number = Number(amount);

  return !Number.isFinite(number) || number <= 0;
}

// The warning a card and the Tracker page show: spent is already past the budget, or (on a
// checklist) the items still to buy would take it past. Worked out from the numbers, so it
// also fits cards saved earlier.
export function budgetAlert(card: BudgetCardData): { kind: "over" | "planned"; text: string } | null {
  const unit = card.unit ? " " + card.unit : "";

  if (card.over) {
    return { kind: "over", text: "Over budget by " + formatAmount(String(Math.abs(Number(card.remaining)))) + unit };
  }

  const coming = Number(card.spent) + Number(card.planned) - Number(card.budget);

  if (card.checklist && Number.isFinite(coming) && coming > 0) {
    return { kind: "planned", text: "The items still to buy would go over budget by " + formatAmount(String(coming)) + unit };
  }

  return null;
}
