import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { BudgetCardData } from "../../types";
import { BudgetsCard } from "./BudgetsCard";

const card = (more: Partial<BudgetCardData>): BudgetCardData => ({
  list_id: "s1", list_name: "Groceries", checklist: false, budget: "5000", unit: "rs", spent: "4200", planned: "0",
  remaining: "800", over: false, skipped: 0, missing: [], converted: [], items: [], as_of: "2026-12-21", sentence: "", ...more,
});
const show = (...budgets: BudgetCardData[]) => render(<BudgetsCard budgets={budgets} />);
const items = () => within(screen.getByRole("list", { name: "Budgets" })).getAllByRole("listitem");

afterEach(cleanup);

describe("the budgets card", () => {
  it("lists every budget with its name, a bar, what was spent and what is left", () => {
    show(card({}), card({ list_id: "s2", list_name: "Trips", budget: "20000", spent: "5000", remaining: "15000" }));

    expect(items()).toHaveLength(2);
    expect(items()[0].textContent).toMatch(/Groceries/);
    expect(items()[0].textContent).toMatch(/4,200 of 5,000 rs/);
    expect(items()[0].textContent).toMatch(/800 rs left/);
    expect(within(items()[0]).getByRole("progressbar", { name: "Groceries: 84% of the budget used" }).getAttribute("aria-valuenow")).toBe("84");
    expect(items()[1].textContent).toMatch(/15,000 rs left/);
  });

  it("says Over budget in words, not only in colour, and fills the bar", () => {
    show(card({ spent: "6000", remaining: "-1000", over: true }));

    expect(items()[0].textContent).toMatch(/Over budget by 1,000 rs/);
    expect(items()[0].textContent).not.toMatch(/left/);
    expect(within(items()[0]).getByRole("progressbar").getAttribute("aria-valuenow")).toBe("100");
  });

  it("shows what is planned on a checklist, and the warning when the rest would go over", () => {
    show(card({ checklist: true, spent: "4000", planned: "1500", remaining: "1000" }));

    expect(items()[0].textContent).toMatch(/Planned 1,500 rs/);
    expect(items()[0].textContent).toMatch(/would go over budget by 500 rs/);
  });

  it("says which units are not counted yet because no rate was given", () => {
    show(card({ missing: ["usd", "eur"] }));

    expect(items()[0].textContent).toMatch(/Not counted yet, no rate for: usd, eur/);
  });

  it("explains that a budget covers everything saved in its list, not one month", () => {
    show(card({}));

    expect(screen.getByText("A budget covers everything saved in its list, not one month.")).toBeTruthy();
  });
});
