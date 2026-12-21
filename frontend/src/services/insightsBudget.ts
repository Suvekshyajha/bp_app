import { formatAmount } from "../components/budgetCards";
import type { BudgetCardData } from "../types";

export interface BudgetShare {
  percent: number; // 0 to 100, whole number, for the bar
  spentText: string; // "4,200 of 5,000 rs"
  over: boolean;
}

// How much of a budget is spent. The bar stops at 100; the words say how far over.
export function budgetShare(card: BudgetCardData): BudgetShare {
  const budget = Number(card.budget);
  const share = budget > 0 ? (100 * Number(card.spent)) / budget : 0;
  const unit = card.unit ? " " + card.unit : "";

  return {
    percent: Math.round(Math.min(100, Math.max(0, share))),
    spentText: `${formatAmount(card.spent)} of ${formatAmount(card.budget)}${unit}`,
    over: card.over,
  };
}
