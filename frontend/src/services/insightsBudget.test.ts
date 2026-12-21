import { describe, expect, it } from "vitest";
import type { BudgetCardData } from "../types";
import { budgetShare } from "./insightsBudget";

const card = (more: Partial<BudgetCardData>): BudgetCardData => ({
  list_id: "s1", list_name: "Groceries", checklist: false, budget: "5000", unit: "rs", spent: "4200", planned: "0",
  remaining: "800", over: false, skipped: 0, missing: [], converted: [], items: [], as_of: "2026-12-21", sentence: "", ...more,
});

describe("budgetShare", () => {
  it("is the share of the budget already spent, with the numbers in words", () => {
    expect(budgetShare(card({}))).toEqual({ percent: 84, spentText: "4,200 of 5,000 rs", over: false });
  });

  it("is capped at 100 when the budget is exceeded, and says it is over", () => {
    expect(budgetShare(card({ spent: "6000", remaining: "-1000", over: true }))).toEqual({
      percent: 100, spentText: "6,000 of 5,000 rs", over: true,
    });
  });

  it("is 0 for a budget of 0, never a division by zero", () => {
    expect(budgetShare(card({ budget: "0", spent: "0", remaining: "0" })).percent).toBe(0);
  });

  it("rounds to a whole percent and never goes below 0", () => {
    expect(budgetShare(card({ budget: "3", spent: "1", remaining: "2" })).percent).toBe(33);
    expect(budgetShare(card({ spent: "-5" })).percent).toBe(0);
  });

  it("leaves out the unit when the budget has none", () => {
    expect(budgetShare(card({ unit: "" })).spentText).toBe("4,200 of 5,000");
  });
});
