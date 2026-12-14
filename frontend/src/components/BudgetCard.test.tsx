import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi, type Mock } from "vitest";
import type { BudgetCardData, BudgetTickResult } from "../types";

const api = vi.hoisted(() => ({ getBudget: vi.fn() }));

vi.mock("../api", async (original) => ({ ...(await original<object>()), ...api }));

import { UnauthorizedError } from "../api";
import { BudgetCard } from "./BudgetCard";

const AS_OF = "2026-12-14T10:00:00+00:00";

function card(more: Partial<BudgetCardData> = {}): BudgetCardData {
  return {
    list_id: "l1", list_name: "Groceries", checklist: true, budget: "5000", unit: "", spent: "60", planned: "40",
    remaining: "4940", over: false, skipped: 0, missing: [], converted: [],
    items: [
      { id: "i1", name: "milk", amount: "60", unit: "", done: true },
      { id: "i2", name: "eggs", amount: "40", unit: "", done: false },
      { id: "i3", name: "bread", amount: "0", unit: "", done: false },
    ],
    as_of: AS_OF, sentence: "Groceries: 4,940 left of 5,000.", ...more,
  };
}

const answer = (more: Partial<BudgetTickResult> = {}): BudgetTickResult =>
  ({ message_id: "m9", text: "Ticked off: eggs. Groceries: 4,900 left of 5,000.", card: card({ remaining: "4900" }), ...more });

let onTick: Mock<(recordId: string, done: boolean, amount?: string) => Promise<BudgetTickResult>>;

beforeEach(() => {
  api.getBudget.mockReset();
  api.getBudget.mockRejectedValue(new Error("not asked"));
  onTick = vi.fn<(recordId: string, done: boolean, amount?: string) => Promise<BudgetTickResult>>();
  onTick.mockResolvedValue(answer());
});
afterEach(cleanup);

const box = (name: string) => screen.getByRole("checkbox", { name: new RegExp(name) }) as HTMLInputElement;

describe("BudgetCard", () => {
  it("shows the sentence, the numbers and the items", () => {
    render(<BudgetCard card={card()} live onTick={onTick} />);

    expect(screen.getByText("Groceries: 4,940 left of 5,000.")).toBeTruthy();
    expect(screen.getByText("5,000")).toBeTruthy();
    expect(screen.getByText("Left")).toBeTruthy();
    expect(screen.getByText("Planned")).toBeTruthy();
    expect(box("milk").checked).toBe(true);
    expect(box("eggs").checked).toBe(false);
    expect(screen.getByText("no price yet")).toBeTruthy();
    expect(screen.getByRole("progressbar").getAttribute("aria-valuenow")).toBe("1");
  });

  it("says over by, when over", () => {
    render(<BudgetCard card={card({ over: true, remaining: "-300", spent: "5300", sentence: "Groceries is over budget by 300." })} live onTick={onTick} />);

    expect(screen.getByText("Over by")).toBeTruthy();
    expect(screen.getByText("300")).toBeTruthy();
    expect(screen.getByRole("progressbar").getAttribute("aria-valuenow")).toBe("100");
  });

  it("has no items or planned for a list that is not a checklist", () => {
    render(<BudgetCard card={card({ checklist: false, items: [], planned: "0" })} live onTick={onTick} />);

    expect(screen.queryByRole("checkbox")).toBeNull();
    expect(screen.queryByText("Planned")).toBeNull();
  });

  it("ticks an item and asks the server for it", async () => {
    render(<BudgetCard card={card()} live onTick={onTick} />);

    fireEvent.click(box("eggs"));

    await waitFor(() => expect(onTick).toHaveBeenCalledWith("i2", true, undefined));
  });

  it("shows the new numbers the server sends back", async () => {
    onTick.mockResolvedValue(answer({ card: card({ remaining: "4900", sentence: "Groceries: 4,900 left of 5,000.", as_of: "2026-12-14T10:05:00+00:00" }) }));
    render(<BudgetCard card={card()} live onTick={onTick} />);

    fireEvent.click(box("eggs"));

    await screen.findByText("Groceries: 4,900 left of 5,000.");
  });

  it("unticks a ticked item", async () => {
    render(<BudgetCard card={card()} live onTick={onTick} />);

    fireEvent.click(box("milk"));

    await waitFor(() => expect(onTick).toHaveBeenCalledWith("i1", false, undefined));
  });

  it("asks for a price before ticking an item that has none, and sends it", async () => {
    render(<BudgetCard card={card()} live onTick={onTick} />);

    fireEvent.click(box("bread"));

    expect(onTick).not.toHaveBeenCalled();
    expect(screen.getByText("How much was the bread?")).toBeTruthy();

    const tickOff = screen.getByRole("button", { name: "Tick off" }) as HTMLButtonElement;
    expect(tickOff.disabled).toBe(true);

    const input = screen.getByLabelText("Price of bread");
    fireEvent.change(input, { target: { value: "abc" } });
    expect(tickOff.disabled).toBe(true);
    fireEvent.change(input, { target: { value: "-5" } });
    expect(tickOff.disabled).toBe(true);

    fireEvent.change(input, { target: { value: "45.50" } });
    fireEvent.click(tickOff);

    await waitFor(() => expect(onTick).toHaveBeenCalledWith("i3", true, "45.50"));
    await waitFor(() => expect(screen.queryByLabelText("Price of bread")).toBeNull());
  });

  it("can drop the price question", () => {
    render(<BudgetCard card={card()} live onTick={onTick} />);

    fireEvent.click(box("bread"));
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));

    expect(screen.queryByLabelText("Price of bread")).toBeNull();
    expect(onTick).not.toHaveBeenCalled();
  });

  it("keeps asking when the server says the item needs a price", async () => {
    onTick.mockResolvedValue({ message_id: "", text: "How much was the eggs?", card: card() });
    render(<BudgetCard card={card()} live onTick={onTick} />);

    fireEvent.click(box("eggs"));

    await screen.findByLabelText("Price of eggs");
    expect(screen.getByText("How much was the eggs?")).toBeTruthy();
  });

  it("says so when the tick fails, and logs out when the session ended", async () => {
    const logout = vi.fn();
    onTick.mockRejectedValueOnce(new Error("down"));
    render(<BudgetCard card={card()} live onTick={onTick} onAuthError={logout} />);

    fireEvent.click(box("eggs"));
    await screen.findByText("Could not update the item. Please try again.");
    expect(logout).not.toHaveBeenCalled();

    onTick.mockRejectedValueOnce(new UnauthorizedError());
    fireEvent.click(box("eggs"));
    await waitFor(() => expect(logout).toHaveBeenCalledTimes(1));
  });

  it("is read-only when it is not the newest card, and says when it was true", () => {
    render(<BudgetCard card={card()} live={false} onTick={onTick} />);

    expect(box("eggs").disabled).toBe(true);
    expect(screen.getByText(/^As of /)).toBeTruthy();

    fireEvent.click(box("eggs"));
    expect(onTick).not.toHaveBeenCalled();
  });

  it("cannot be ticked when nothing can send the tick", () => {
    render(<BudgetCard card={card()} live />);

    expect(box("eggs").disabled).toBe(true);
  });

  it("looks again when the window gets focus, and shows what it finds", async () => {
    render(<BudgetCard card={card()} live onTick={onTick} />);
    api.getBudget.mockResolvedValue(card({ sentence: "Groceries: 4,000 left of 5,000.", as_of: "2026-12-14T11:00:00+00:00" }));

    act(() => { window.dispatchEvent(new Event("focus")); });

    await screen.findByText("Groceries: 4,000 left of 5,000.");
    expect(api.getBudget).toHaveBeenCalledWith("l1");
  });

  it("keeps what it shows when looking again fails, and never looks again when it is a snapshot", async () => {
    const { unmount } = render(<BudgetCard card={card()} live onTick={onTick} />);

    act(() => { window.dispatchEvent(new Event("focus")); });
    await waitFor(() => expect(api.getBudget).toHaveBeenCalledTimes(1));
    expect(screen.getByText("Groceries: 4,940 left of 5,000.")).toBeTruthy();
    unmount();

    api.getBudget.mockClear();
    render(<BudgetCard card={card()} live={false} onTick={onTick} />);
    act(() => { window.dispatchEvent(new Event("focus")); });

    expect(api.getBudget).not.toHaveBeenCalled();
  });

  it("does not let an older look replace a newer card", async () => {
    render(<BudgetCard card={card({ sentence: "Newest.", as_of: "2026-12-14T12:00:00+00:00" })} live onTick={onTick} />);
    api.getBudget.mockResolvedValue(card({ sentence: "Older.", as_of: "2026-12-14T11:00:00+00:00" }));

    act(() => { window.dispatchEvent(new Event("focus")); });
    await waitFor(() => expect(api.getBudget).toHaveBeenCalled());

    expect(screen.getByText("Newest.")).toBeTruthy();
    expect(screen.queryByText("Older.")).toBeNull();
  });

  it("shows the notes about rates that the sentence carries", () => {
    const note = "Groceries: 4,900 INR left of 5,000 INR. Not counted yet (no rate): Rs. Tell me the rate, for example: 1 INR = 1.6 Rs.";
    render(<BudgetCard card={card({ unit: "INR", missing: ["Rs"], sentence: note })} live onTick={onTick} />);

    expect(screen.getByText(note)).toBeTruthy();
  });

  it("shows a warning when the list is over budget", () => {
    render(<BudgetCard card={card({ over: true, remaining: "-300", spent: "5300", sentence: "Groceries is over budget by 300." })} live onTick={vi.fn()} />);

    expect(document.querySelector(".budget-card-alert")?.textContent).toContain("Over budget by 300");
  });

  it("warns when the items still to buy would pass the budget", () => {
    render(<BudgetCard card={card({ budget: "100", spent: "0", planned: "150", remaining: "100" })} live onTick={vi.fn()} />);

    expect(document.querySelector(".budget-card-alert")?.textContent).toContain("would go over budget by 50");
  });

  it("shows no warning while the budget holds", () => {
    render(<BudgetCard card={card()} live onTick={vi.fn()} />);

    expect(document.querySelector(".budget-card-alert")).toBeNull();
  });
});
