import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ExpenseRecord } from "../types";
import { KindOverview } from "./KindOverview";

let n = 0;
const rec = (category: string, entryDate: string, amount = "1", unit = ""): ExpenseRecord => ({ id: "r" + ++n, amount, unit, category, entryDate });
const TODAY = "2026-12-21"; // a Monday

afterEach(cleanup);

describe("habits", () => {
  const show = (records: ExpenseRecord[] | null, onMarkDone = vi.fn(), capped = false) =>
    render(<KindOverview kind="habit" records={records} capped={capped} today={TODAY} onMarkDone={onMarkDone} />);

  it("says it is loading", () => {
    show(null);

    expect(screen.getByRole("status").textContent).toBe("Loading…");
  });

  it("asks for a first habit when there are none", () => {
    show([]);

    expect(screen.getByText(/No habits yet/)).toBeTruthy();
  });

  it("shows each habit with its streak, best and days this month, in words", () => {
    show([rec("meditate", "2026-12-19"), rec("meditate", "2026-12-20"), rec("meditate", "2026-12-21"), rec("meditate", "2026-12-01")]);

    const card = screen.getByRole("listitem", { name: "meditate" });

    expect(within(card).getByText("Current streak: 3 days")).toBeTruthy();
    expect(within(card).getByText("Best streak: 3 days")).toBeTruthy();
    expect(within(card).getByText("4 days this month")).toBeTruthy();
    expect(within(card).getByText("✓ Done today")).toBeTruthy();
    expect(within(card).queryByRole("button")).toBeNull();
  });

  it("uses the singular for one day", () => {
    show([rec("read", "2026-12-21")]);

    expect(screen.getByText("Current streak: 1 day")).toBeTruthy();
    expect(screen.getByText("1 day this month")).toBeTruthy();
  });

  it("offers Mark as done for a habit not done yet, and reports its name", () => {
    const onMarkDone = vi.fn();
    show([rec("meditate", "2026-12-20")], onMarkDone);

    fireEvent.click(screen.getByRole("button", { name: "Mark as done: meditate" }));

    expect(onMarkDone).toHaveBeenCalledWith("meditate");
    expect(screen.getByText("Current streak: 1 day")).toBeTruthy(); // yesterday keeps it alive
  });

  it("warns when only the newest records were read", () => {
    show([rec("read", "2026-12-21")], vi.fn(), true);

    expect(screen.getByText(/Only the newest 1000 records were read/)).toBeTruthy();
  });
});

describe("measures", () => {
  const water = (d: string, amount: string, unit = "ml") => rec("water", d, amount, unit);
  const total = (records: ExpenseRecord[] | null) =>
    render(<KindOverview kind="total" records={records} capped={false} today={TODAY} onMarkDone={vi.fn()} />);
  const average = (records: ExpenseRecord[] | null) =>
    render(<KindOverview kind="average" records={records} capped={false} today={TODAY} onMarkDone={vi.fn()} />);

  it("asks for a first record when there are none", () => {
    total([]);

    expect(screen.getByText(/Nothing logged yet/)).toBeTruthy();
  });

  it("adds up a week and compares it with the one before, exactly", () => {
    total([water("2026-12-21", "500.5"), water("2026-12-21", "250.25"), water("2026-12-19", "300"), water("2026-12-14", "100.1")]);

    expect(screen.getByText("This week: 750.75 ml · last week: 400.1 ml")).toBeTruthy();
  });

  it("says an average is per day logged", () => {
    average([rec("sleep", "2026-12-21", "7", "hours"), rec("sleep", "2026-12-22", "8", "hours"), rec("sleep", "2026-12-15", "6.5", "hours")].map((r) => r));

    expect(screen.getByText("Average a day this week: 7 hours · last week: 6.5 hours")).toBeTruthy();
  });

  it("never mixes units: one block per unit", () => {
    total([water("2026-12-21", "500"), water("2026-12-21", "2", "litre")]);

    expect(screen.getAllByRole("heading", { level: 3 }).map((h) => h.textContent)).toEqual(["litre", "ml"]);
  });

  it("says nothing was logged for a week without records, never 0", () => {
    total([water("2026-12-10", "500")]);

    expect(screen.getByText("This week: nothing logged · last week: nothing logged")).toBeTruthy();
  });

  it("names the first and last day under the bars", () => {
    const { container } = total([water("2026-12-21", "500"), water("2026-12-10", "250")]);

    expect(container.querySelector(".insights-ends")?.textContent).toBe("10 Dec21 Dec");
  });

  it("gives every day a text label, for people who cannot see the bars", () => {
    total([water("2026-12-21", "500"), water("2026-12-20", "250")]);

    expect(screen.getByLabelText(/Last 14 days in ml/).textContent).toMatch(/500/);
    expect(screen.getAllByRole("listitem").some((item) => /250 ml/.test(item.textContent ?? ""))).toBe(true);
  });
});

describe("reading", () => {
  const book = (title: string, d: string) => rec(title, d, "1", "book");
  const show = (records: ExpenseRecord[] | null) =>
    render(<KindOverview kind="reading" records={records} capped={false} today={TODAY} onMarkDone={vi.fn()} />);

  it("asks for a first book when there are none", () => {
    show([]);

    expect(screen.getByText(/No books yet/)).toBeTruthy();
  });

  it("counts this year and this month and lists the newest first", () => {
    show([book("dune", "2026-12-02"), book("emma", "2026-03-10"), book("ulysses", "2025-12-30")]);

    expect(screen.getByText("2 books this year · 1 this month")).toBeTruthy();
    expect(screen.getAllByRole("listitem").map((li) => li.textContent)).toEqual([
      expect.stringContaining("dune"), expect.stringContaining("emma"), expect.stringContaining("ulysses"),
    ]);
  });

  it("uses the singular for one book", () => {
    show([book("dune", "2026-12-02")]);

    expect(screen.getByText("1 book this year · 1 this month")).toBeTruthy();
  });
});
