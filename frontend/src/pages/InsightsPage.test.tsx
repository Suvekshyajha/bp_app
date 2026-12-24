import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ExpenseRecord, JournalDay, TrackerList } from "../types";
import { InsightsPage } from "./InsightsPage";
import type { InsightsData } from "./useInsightsData";

// The loading itself is tested with the hook
const { state } = vi.hoisted(() => ({ state: { data: {} as unknown } }));
vi.mock("./useInsightsData", () => ({ useInsightsData: () => state.data }));

const list = (id: string, name: string, kind: TrackerList["kind"]): TrackerList => ({ id, name, kind, isDefault: false, count: 0, checklist: false });
const rec = (id: string, listId: string, category: string, amount: string, unit: string, entryDate: string): ExpenseRecord => ({ id, listId, category, amount, unit, entryDate });
const LISTS = [list("s", "Expenses", "spending"), list("w", "Gym", "workout"), list("h", "Habits", "habit")];
const RECORDS = [
  rec("1", "s", "Food", "300", "Rs", "2026-12-05"), rec("2", "s", "food", "100", "rs", "2026-12-06"), rec("3", "s", "Food", "250", "Rs", "2026-11-10"),
  rec("4", "s", "Rent", "9000", "Rs", "2026-11-28"), rec("5", "s", "Books", "20", "USD", "2026-12-07"), rec("6", "s", "Food", "50", "Rs", "2026-12-08"),
  rec("7", "w", "run", "5", "km", "2026-12-05"), rec("8", "h", "meditate", "1", "", "2026-12-05"),
];
const DAYS: JournalDay[] = [1, 2, 3, 8].map((n) => ({ date: `2026-12-0${n}`, count: 1, mood: 4 }));
const retry = vi.fn();

const give = (more: Partial<InsightsData> = {}, lists = LISTS, items = RECORDS, days = DAYS) => {
  state.data = {
    lists: { status: "ready", data: lists }, records: { status: "ready", data: { items, capped: false, from: "", to: "" } },
    days: { status: "ready", data: days }, budgets: { status: "ready", data: [] }, retry, ...more,
  } satisfies InsightsData;
};
const open = (now = new Date(2026, 11, 24, 12)) => {
  vi.useFakeTimers({ now, toFake: ["Date"] });
  return render(<MemoryRouter><InsightsPage displayName="Asha" onLogout={vi.fn()} /></MemoryRouter>);
};
const month = () => screen.getByTestId("insights-month").textContent;
const tiles = () => within(screen.getByRole("list", { name: "This month in short" })).getAllByRole("listitem").map((tile) => tile.textContent);
const headings = () => screen.getAllByRole("heading", { level: 2 }).map((heading) => heading.textContent);

beforeEach(() => give());
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.clearAllMocks();
});

describe("the Insights page", () => {
  it("starts with the month in short: the same days compared, spellings joined, currencies apart", () => {
    open();

    expect(tiles()[0]).toMatch(/^Spent450 Rs200 Rs more than by /); // 28 November is not compared yet, 20 USD is not added
    expect(tiles()[1]).toMatch(/^Trained1 day/);
    expect(tiles()[2]).toMatch(/^Wrote4 days/);
    expect(tiles()[3]).toMatch(/^Mood4\.0 of 5Good/);
  });

  it("shows another currency on a click", () => {
    open();
    fireEvent.click(screen.getByRole("button", { name: "USD" }));

    expect(tiles()[0]).toMatch(/^Spent20 USD/);
  });

  it("shows only the parts that are used", () => {
    open();
    expect(headings()).toEqual(expect.arrayContaining(["Where your money went", "Spending through the month", "Days you trained and wrote", "Habits and measures"]));
    expect(headings()).not.toContain("Budgets");

    cleanup();
    give({}, [LISTS[0]], RECORDS, []);
    open();
    expect(headings()).toEqual(expect.arrayContaining(["Where your money went"]));
    expect(headings().join()).not.toMatch(/Mood|trained|wrote|Habits/);
  });

  it("says where to start when there is nothing at all", () => {
    give({}, [LISTS[0]], [], []);
    open();

    expect(screen.getByRole("heading", { name: "Nothing to show for December 2026" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Open the Tracker" }).getAttribute("href")).toBe("/expenses");
  });

  it("names what could not be loaded, keeps the rest and tries again", () => {
    give({ days: { status: "error" } });
    open();

    expect(screen.getByRole("alert").textContent).toMatch(/Could not load your journal/);
    expect(tiles()[0]).toMatch(/^Spent/);
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(retry).toHaveBeenCalledOnce();
  });

  it("says that it is loading, and not that there is nothing", () => {
    give({ lists: { status: "loading" }, records: { status: "loading" }, days: { status: "loading" }, budgets: { status: "loading" } });
    open();

    expect(screen.getByRole("status").textContent).toBe("Adding up your month…");
    expect(screen.queryByText(/Nothing to show/)).toBeNull();
  });

  it("says when only the newest records were read", () => {
    give({ records: { status: "ready", data: { items: RECORDS, capped: true, from: "", to: "" } } });
    open();

    expect(screen.getByText(/Only your newest 1,000 records were read/)).toBeTruthy();
  });
});

describe("the month picker", () => {
  it("starts on the current month and cannot go past it", () => {
    open();

    expect(month()).toBe("December 2026");
    expect((screen.getByRole("button", { name: "Next month" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.queryByRole("button", { name: "This month" })).toBeNull();
  });

  it("goes back and forward over the year, and returns to this month", () => {
    open(new Date(2026, 0, 15, 12));

    fireEvent.click(screen.getByRole("button", { name: "Previous month" }));
    expect(month()).toBe("December 2025");
    fireEvent.click(screen.getByRole("button", { name: "Previous month" }));
    fireEvent.click(screen.getByRole("button", { name: "Next month" }));
    expect(month()).toBe("December 2025");
    fireEvent.click(screen.getByRole("button", { name: "This month" }));

    expect(month()).toBe("January 2026");
    expect(screen.queryByRole("button", { name: "This month" })).toBeNull();
  });

  it("compares a finished month whole", () => {
    open();
    fireEvent.click(screen.getByRole("button", { name: "Previous month" }));

    expect(tiles()[0]).toMatch(/^Spent9,250 Rs/);
  });
});
