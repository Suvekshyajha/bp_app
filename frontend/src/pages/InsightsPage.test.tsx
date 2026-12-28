import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { longDay } from "../services/insightsPeriod";
import type { ExpenseRecord, JournalDay, TrackerList } from "../types";
import { InsightsPage } from "./InsightsPage";
import type { InsightsData } from "./useInsightsData";

// The loading itself is tested with the hook
const { state } = vi.hoisted(() => ({ state: { data: {} as unknown } }));
const { getJournal, getSpendingTypes } = vi.hoisted(() => ({ getJournal: vi.fn(), getSpendingTypes: vi.fn() }));
vi.mock("../api", async (original) => ({ ...(await original<typeof import("../api")>()), getJournal, getSpendingTypes }));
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
const MONTH = "Your month, day by day";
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
const part = (name: string) => screen.getByRole("region", { name });
const headline = (name: string) => part(name).querySelector(".insights-headline")?.textContent;
const spent = (id: string, unit: string, day: number, category = "Food") => rec(id, "s", category, "10", unit, `2026-12-${String(day).padStart(2, "0")}`);
const tileButton = (label: string) => within(screen.getByRole("list", { name: "Your month at a glance" })).getByRole("button", { name: new RegExp("^" + label) });
const tile = (label: string) => tileButton(label).textContent?.trim();
const headings = () => screen.getAllByRole("heading", { level: 2 }).map((heading) => heading.textContent);

beforeEach(() => {
  give();
  getSpendingTypes.mockRejectedValue(new Error("off"));
  getJournal.mockResolvedValue({ items: [{ id: "j", title: "A good run", entryDate: "2026-12-08", preview: "Felt light." }], total: 1, matched: 1 });
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.clearAllMocks();
});

describe("the Insights page", () => {
  it("answers three questions, one sentence each: the same days compared, spellings joined, currencies apart", () => {
    open();

    expect(headings()).toEqual([MONTH, longDay("2026-12-08"), "Your last week", "Money", "Journal and mood", "Habits"]);
    expect(headline("Money")).toBe("You spent 450 Rs in December 2026."); // 28 November is not compared yet, 20 USD is not added
    expect(headline("Habits")).toBe("You trained on 1 day in December 2026.");
    expect(headline("Journal and mood")).toBe("You wrote on 4 days in December 2026.");
    expect(part("Journal and mood").textContent).toMatch(/Your mood was 4\.0 of 5 \(Good\)/);
    expect(part("Habits").textContent).toMatch(/Meditate1 of 24 days/);
  });

  it("reviews the last full week with the running month only", () => {
    give({}, LISTS, [rec("1", "s", "Food", "300", "Rs", "2026-12-15"), rec("2", "s", "Food", "100", "Rs", "2026-12-08")]);
    open();

    expect(part("Your last week").textContent).toMatch(/14 Dec to 20 Dec.*Spent300 Rs200 Rs more than the week before/);
    fireEvent.click(screen.getByRole("button", { name: "Previous month" }));
    expect(screen.queryByRole("region", { name: "Your last week" })).toBeNull();
  });

  it("opens an exercise to its days", () => {
    open();
    fireEvent.click(within(part("Habits")).getByRole("button", { name: /^Run1 day/ }));

    expect(within(part("Habits")).getByRole("list", { name: "Run: entries" }).textContent).toMatch(/5 km$/);
  });

  it("switches the currency inside Money only", () => {
    open();
    fireEvent.click(within(within(part("Money")).getByRole("group", { name: "Currency" })).getByRole("button", { name: "USD" }));

    expect(headline("Money")).toBe("You spent 20 USD in December 2026.");
    expect(screen.getAllByRole("group", { name: "Currency" })).toHaveLength(1);
  });

  it("shows what was bought, and packets of milk with the reason they are not in the total", () => {
    give({}, LISTS, [rec("1", "s", "Milk", "62", "packets", "2026-12-08"), rec("2", "s", "Food", "300", "Rs", "2026-12-05"), rec("3", "s", "Bus", "30", "", "2026-12-06"), rec("4", "s", "Book", "9", "USD", "2026-12-04")], []);
    open();

    expect(headline("Money")).toBe("You spent 300 Rs in December 2026.");
    expect(within(part("Money")).getByRole("list", { name: "What you bought" }).textContent).toMatch(/^Food.*300 RsBook.*9 USD$/);
    expect(within(part("Money")).getByRole("list", { name: "Not in your total" }).textContent).toMatch(/^Milk.*no price saved62 packetsBus.*no currency saved30$/);
    expect(part("Habits").textContent).not.toMatch(/packets/);
    fireEvent.click(screen.getByRole("button", { name: new RegExp("^" + longDay("2026-12-06") + ":") }));
    expect(within(part(longDay("2026-12-06"))).getByRole("group", { name: "Bought, not in your total" }).textContent).toMatch(/Bus30, no currency/);
  });

  it("counts an amount without a currency in the only one there is, and says so", () => {
    give({}, LISTS, [rec("1", "s", "Food", "300", "Rs", "2026-12-05"), rec("2", "s", "Bus", "30", "", "2026-12-06")], []);
    open();

    expect(tile("Spent")).toBe("Spent330 Rs");
    expect(part("Money").textContent).toMatch(/Includes 1 entry saved without a currency \(30 Rs\), counted as Rs/);
    expect(within(part("Money")).getByRole("list", { name: "What you bought" }).textContent).toMatch(/^Bus.*no currency saved30 Rs/);
  });

  it("shows what is still to buy and which lists add nothing yet", () => {
    const groceries = { ...list("g", "Groceries", "spending"), checklist: true };
    give({}, [...LISTS, groceries], [rec("1", "s", "Food", "300", "Rs", "2026-12-05"), { ...rec("2", "g", "Rice", "900", "Rs", "2026-12-06"), done: false }], []);
    open();

    expect(headline("Money")).toBe("You spent 300 Rs in December 2026.");
    expect(within(part("Money")).getByRole("list", { name: "Still to buy" }).textContent).toMatch(/^Rice.*900 Rs$/);
    expect(within(part("Money")).getByRole("list", { name: "Lists with nothing in the total" }).textContent).toMatch(/^Groceries1 not ticked yet/);
    expect(within(part("Money")).getByRole("link", { name: "Open Groceries" }).getAttribute("href")).toBe("/expenses?list=g");
  });

  it("says that no money was saved when there are only quantities", () => {
    give({}, [LISTS[0]], [rec("1", "s", "Milk", "62", "packets", "2026-12-08")], []);
    open();

    expect(tile("Spent")).toBe("SpentNothing yet");
    expect(headline("Money")).toBeUndefined();
    expect(part("Money").textContent).toMatch(/62 packets.*No prices saved yet/);
  });

  it("shows the categories from the first entry, and the line and a daily average from five days", async () => {
    give({}, [LISTS[0]], [1, 2, 3, 4].map((day) => spent("a" + day, "Rs", day)), []);
    open();
    expect(await within(part("Money")).findByRole("list", { name: "Spending by item" })).toBeTruthy();
    expect(part("Money").textContent).not.toMatch(/Day by day|a day/);

    cleanup();
    give({}, [LISTS[0]], [1, 2, 3, 4, 5].map((day) => spent("a" + day, "Rs", day, day > 3 ? "Bus" : "Food")), []);
    open();
    expect(await within(part("Money")).findByRole("list", { name: "Spending by item" })).toBeTruthy();
    expect(within(part("Money")).getByText("Day by day")).toBeTruthy();
  });

  it("adds up money from every list but the workouts, by list, type or item, with a circle and one total", async () => {
    getSpendingTypes.mockResolvedValue({ food: "Food and drinks", bus: "Transport", taxi: "Transport" });
    give({}, [LISTS[0], LISTS[1], list("t", "Trips", "total"), list("a", "Water", "total")], [
      rec("1", "s", "Food", "300", "Rs", "2026-12-05"), rec("2", "s", "Bus", "50", "Rs", "2026-12-06"), rec("3", "t", "Taxi", "400", "rs", "2026-12-07"),
      rec("4", "a", "water", "500", "ml", "2026-12-07"), rec("5", "w", "coach", "900", "Rs", "2026-12-07"), rec("6", "t", "Gum", "5", "Rs", "2026-12-07"),
    ]);
    open();
    const bars = (by: string) => [...within(part("Money")).getByRole("list", { name: "Spending by " + by }).querySelectorAll(".insights-row")].map((row) => row.textContent);
    expect(bars("list")).toEqual(["Trips405 Rs 54%", "Expenses350 Rs 46%"]); // the lists come first
    expect(within(part("Money")).getByRole("img", { name: "Spending by list: Trips 54%, Expenses 46%" })).toBeTruthy();
    fireEvent.click(within(part("Money")).getByRole("button", { name: "Type" }));
    await within(part("Money")).findByRole("list", { name: "Spending by type" });

    expect(getSpendingTypes.mock.calls).toEqual([["2026-11-01", "2026-12-24"]]);
    expect(tile("Spent")).toBe("Spent755 Rs"); // not the coach in the workout list
    expect(bars("type")).toEqual(["Transport450 Rs 60%", "Food and drinks300 Rs 40%", "Other5 Rs under 1%"]);
    expect(part("Money").querySelector(".insights-total")?.textContent).toBe("Total4 entries from 2 lists755 Rs");
    fireEvent.click(within(part("Money")).getByRole("button", { name: /^Transport/ }));
    expect(within(part("Money")).getByRole("list", { name: "Transport: entries" }).textContent).toMatch(/^Taxi, .*400 RsBus, .*50 Rs$/);

    fireEvent.click(within(part("Money")).getByRole("button", { name: "List" }));
    expect(bars("list")).toEqual(["Trips405 Rs 54%", "Expenses350 Rs 46%"]);
    expect(part("Habits").textContent).toMatch(/Water500 ml/);
    expect(part("Habits").textContent).not.toMatch(/Trips/); // its money is under Money
  });

  it("says how many days of mood are missing, and where to log one", () => {
    give({}, LISTS, [], [{ date: "2026-12-01", count: 1, mood: 4 }]);
    open();

    expect(tile("Mood")).toBe("MoodNot yetLog 2 more days to see it");
    expect(within(part("Journal and mood")).getByRole("link", { name: "Log mood" }).getAttribute("href")).toBe("/journal");
  });

  it("explains a section on request, with one button each", () => {
    open();
    expect(screen.queryByText(/Checklist items count once you tick them/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "How Money is worked out" }));

    expect(screen.getByText(/Checklist items count once you tick them/)).toBeTruthy();
    expect(screen.getAllByRole("button", { name: /is worked out$/ })).toHaveLength(3);
  });

  it("keeps every part and gives each empty one an action", () => {
    give({}, LISTS, [], []);
    open();

    expect(headings()).toEqual([MONTH, "Your last week", "Money", "Journal and mood", "Habits"]);
    const actions = screen.getAllByRole("link").filter((link) => link.className === "insights-action").map((link) => [link.textContent, link.getAttribute("href")]);
    expect(actions).toEqual([["Add spending", "/expenses"], ["Write in your journal", "/journal"], ["Log mood", "/journal"], ["Log a workout", "/expenses?list=w"]]);
    expect(["Spent", "Trained", "Wrote"].map(tile)).toEqual(["SpentNothing yet", "TrainedNone yet", "WroteNone yet"]);
  });

  it("sums up the month in four tiles, currencies apart, and compares only with something", () => {
    open();

    expect(tile("Spent")).toBe("Spent450 Rs200 Rs more than the same days in NovemberAlso 20 USD");
    expect(tile("Trained")).toBe("Trained1 day");
    expect(tile("Wrote")).toBe("Wrote4 days");
    expect(tile("Mood")).toBe("Mood4.0 of 5Good");
  });

  it("jumps from a tile to its part, with the keyboard too", () => {
    open();

    for (const [label, heading] of [["Spent", "Money"], ["Trained", "Habits"], ["Wrote", "Journal and mood"], ["Mood", "Mood"]]) {
      fireEvent.click(tileButton(label));
      expect(document.activeElement?.textContent).toBe(heading);
    }
  });

  it("names what could not be loaded, keeps the rest and tries again", () => {
    give({ days: { status: "error" } });
    open();

    expect(screen.getByRole("alert").textContent).toMatch(/Could not load your journal/);
    expect(headline("Money")).toMatch(/^You spent/);
    expect(tile("Wrote")).toBe("WroteNot loaded"); // not "None"
    expect(screen.queryByRole("region", { name: "Journal and mood" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(retry).toHaveBeenCalledOnce();
  });

  it("says that it is loading, and not that there is nothing", () => {
    give({ lists: { status: "loading" }, records: { status: "loading" }, days: { status: "loading" }, budgets: { status: "loading" } });
    open();

    expect(screen.getByRole("status").textContent).toBe("Adding up your month…");
    expect(tile("Spent")).toBe("Spent…");
    expect(screen.queryByText(/None|Nothing/)).toBeNull();
  });

  it("says when only the newest records were read", () => {
    give({ records: { status: "ready", data: { items: RECORDS, capped: true, from: "", to: "" } } });
    open();

    expect(screen.getByText(/Only your newest 1,000 records were read/)).toBeTruthy();
  });
});

describe("the calendar", () => {
  const dayButton = (day: number) => screen.getByRole("button", { name: new RegExp("^" + longDay(`2026-12-${String(day).padStart(2, "0")}`) + ":") }) as HTMLButtonElement;

  it("shows the whole month even with nothing saved, and says when a day gets a mark", () => {
    give({}, [LISTS[0]], [], []);
    open();

    expect(within(screen.getByRole("list", { name: "Days of the month" })).getAllByRole("button")).toHaveLength(31);
    expect(screen.getByText(/A day gets a mark when you spend, train or write/)).toBeTruthy();
    expect(dayButton(25).disabled).toBe(true); // still to come
  });

  it("marks money, training and writing, in words too", () => {
    open();

    expect(dayButton(5).getAttribute("aria-label")).toBe(longDay("2026-12-05") + ": spent money, trained");
    expect(dayButton(8).getAttribute("aria-label")).toBe(longDay("2026-12-08") + ": spent money, wrote");
    expect(dayButton(9).getAttribute("aria-label")).toBe(longDay("2026-12-09") + ": nothing marked");
  });

  it("opens on the newest day with a mark and reads the journal of that day only", async () => {
    open();

    expect(dayButton(8).getAttribute("aria-pressed")).toBe("true");
    expect(await within(part(longDay("2026-12-08"))).findByText("A good run")).toBeTruthy();
    expect(getJournal.mock.calls).toEqual([[{ from: "2026-12-08", to: "2026-12-08", limit: 20 }]]);
  });

  it("shows what was saved on the day that is chosen", () => {
    open();
    fireEvent.click(dayButton(5));
    const panel = within(part(longDay("2026-12-05")));

    expect(panel.getByRole("group", { name: "Spent" }).textContent).toMatch(/Food300 Rs/);
    expect(panel.getByRole("group", { name: "Trained" }).textContent).toMatch(/Run5 km/);
    expect(panel.getByRole("group", { name: "Also saved" }).textContent).toMatch(/MeditateDone/);
    expect(panel.queryByRole("group", { name: "Wrote" })).toBeNull();

    fireEvent.click(dayButton(9));
    expect(part(longDay("2026-12-09")).textContent).toMatch(/Nothing saved on this day/);
  });

  it("is one stop for Tab, and the arrow keys stay inside the days that have been", () => {
    open();
    const grid = screen.getByRole("list", { name: "Days of the month" });
    expect(within(grid).getAllByRole("button").filter((button) => button.tabIndex === 0)).toEqual([dayButton(8)]);

    fireEvent.keyDown(dayButton(8), { key: "ArrowUp" });
    expect(document.activeElement).toBe(dayButton(1));
    fireEvent.keyDown(dayButton(1), { key: "ArrowLeft" });
    expect(document.activeElement).toBe(dayButton(1));
    fireEvent.keyDown(dayButton(1), { key: "End" });
    expect(document.activeElement).toBe(dayButton(24));
    fireEvent.keyDown(dayButton(24), { key: "ArrowRight" });
    expect(document.activeElement).toBe(dayButton(24));
  });

  it("never calls a day empty when something could not be loaded", () => {
    give({ records: { status: "error" }, days: { status: "error" } });
    open();

    expect(screen.queryByText(/Nothing is marked/)).toBeNull();
    expect(screen.getByText(/^Not loaded: your lists and your journal/)).toBeTruthy();
    expect(screen.queryAllByRole("button", { name: /nothing marked/ })).toEqual([]);
  });

  it("tries the journal again after a failure", async () => {
    getJournal.mockRejectedValueOnce(new Error("down"));
    open();
    fireEvent.click(await within(part(longDay("2026-12-08"))).findByRole("button", { name: "Try again" }));

    expect(await screen.findByText("A good run")).toBeTruthy();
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

    expect(headline("Money")).toMatch(/^You spent 9,250 Rs in November 2026/);
  });
});
