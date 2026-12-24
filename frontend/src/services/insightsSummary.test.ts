import { describe, expect, it } from "vitest";
import type { BudgetCardData } from "../types";
import { periodOf } from "./insightsPeriod";
import type { CategoryRow, SpendingSummary } from "./insightsSpending";
import { budgetTile, daysTile, highlights, moodTile, spentTile } from "./insightsSummary";

const DEC = { ...periodOf({ year: 2026, month: 11 }, "2026-12-24"), against: "by 24 Nov" }; // the date format is the reader's own
const row = (category: string, current: string, previous: string, share = 10): CategoryRow => ({ category, current, previous, delta: String(Number(current) - Number(previous)), share });
const summary = (total: string, before: string, ...rows: CategoryRow[]): SpendingSummary => ({ total, before, delta: String(Number(total) - Number(before)), perDay: 0, rows });
const budget = (more: Partial<BudgetCardData>): BudgetCardData => ({
  list_id: "b", list_name: "Groceries", checklist: false, budget: "5000", unit: "rs", spent: "1000", planned: "0", remaining: "4000",
  over: false, skipped: 0, missing: [], converted: [], items: [], as_of: "", sentence: "", ...more,
});

describe("the tiles", () => {
  it("say what was spent and how it compares", () => {
    expect(spentTile(summary("23685", "24585"), "Rs", DEC)).toMatchObject({ value: "23,685 Rs", note: "900 Rs less than by 24 Nov" });
    expect(spentTile(summary("50", "50"), "Rs", DEC).note).toBe("the same as by 24 Nov");
    expect(spentTile(summary("50", "0"), "Rs", DEC).note).toBe("nothing saved by 24 Nov to compare");
  });

  it("add budgets of one currency, and only count those of several", () => {
    expect(budgetTile([])).toBeNull();
    expect(budgetTile([budget({})])).toMatchObject({ label: "Budget left", value: "4,000 rs", note: "20% used in Groceries" });
    expect(budgetTile([budget({}), budget({ spent: "4000" })])).toMatchObject({ value: "5,000 rs", note: "50% used in 2 budgets" });
    expect(budgetTile([budget({}), budget({ unit: "usd" })])).toMatchObject({ value: "All fine", note: "2 of 2 within budget" });
  });

  it("never hide a budget that is over behind one that is not", () => {
    expect(budgetTile([budget({ spent: "5600", remaining: "-600", over: true })])).toMatchObject({ label: "Over budget", value: "600 rs" });
    expect(budgetTile([budget({}), budget({ spent: "5600", over: true })])).toMatchObject({ value: "1 over", note: "1 of 2 within budget" });
  });

  it("count days", () => {
    expect(daysTile("trained", { now: 8, before: 6 }, DEC)).toMatchObject({ value: "8 days", note: "2 more than by 24 Nov" });
    expect(daysTile("wrote", { now: 1, before: 3 }, DEC)).toMatchObject({ value: "1 day", note: "2 fewer than by 24 Nov" });
  });

  it("show mood with its scale, and call a small difference the same", () => {
    expect(moodTile({ mood: 3.4, days: 10 }, { mood: 3.3, days: 9 }, DEC)).toMatchObject({ value: "3.4 of 5", note: "Okay, about the same as by 24 Nov" });
    expect(moodTile({ mood: 4.2, days: 10 }, { mood: 3.3, days: 9 }, DEC)?.note).toBe("Good, better than by 24 Nov");
    expect(moodTile({ mood: 4.2, days: 10 }, { mood: 3, days: 1 }, DEC)?.note).toBe("Good, from 10 days");
    expect(moodTile({ mood: 5, days: 2 }, { mood: null, days: 0 }, DEC)?.value).toBe("Too early");
    expect(moodTile({ mood: null, days: 0 }, { mood: 3, days: 9 }, DEC)).toBeNull();
  });
});

describe("highlights", () => {
  const nothing = { summary: null, unit: "Rs", period: DEC, budgets: [], trained: null };

  it("name the biggest rise and fall, a full budget and a change in training", () => {
    expect(highlights({
      ...nothing, trained: { now: 8, before: 5 }, budgets: [budget({ spent: "4400", remaining: "600" })],
      summary: summary("1000", "1000", row("shopping", "500", "200"), row("food", "300", "250"), row("taxi", "200", "550")),
    })).toEqual([
      "Groceries has 600 rs left: 88% of the budget is used.",
      "Shopping went up the most: 300 Rs more than by 24 Nov.",
      "Taxi went down the most: 350 Rs less than by 24 Nov.",
      "You trained on 8 days, 3 more than by 24 Nov.",
    ]);
  });

  it("say nothing about small changes, or when there is nothing to compare with", () => {
    expect(highlights({ ...nothing, trained: { now: 8, before: 7 }, summary: summary("1000", "1000", row("food", "1000", "980")) })).toEqual([]);
    expect(highlights({ ...nothing, summary: summary("1000", "0", row("food", "600", "0"), row("taxi", "400", "0")) })).toEqual([]);
    expect(highlights(nothing)).toEqual([]);
  });

  it("say when one category is a big part, and when a budget is over", () => {
    expect(highlights({ ...nothing, budgets: [budget({ over: true, remaining: "-600" })], summary: summary("1000", "0", row("rent", "510", "0", 51), row("food", "490", "0", 49)) }))
      .toEqual(["Groceries is over budget by 600 rs.", "Rent is 51% of what you spent."]);
  });
});
