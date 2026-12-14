import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import * as api from "../api";
import { dateRange, localDate, readableDate } from "../services/journalText";
import { ExpensePage } from "./ExpensePage";

vi.mock("../api", async (original) => ({
  ...(await original<typeof import("../api")>()),
  getRecords: vi.fn(),
  saveRecord: vi.fn(),
  deleteRecord: vi.fn(),
  getRecordTotals: vi.fn(),
  getRecordUnits: vi.fn(),
  getTrackerLists: vi.fn(),
  createTrackerList: vi.fn(),
  renameTrackerList: vi.fn(),
  deleteTrackerList: vi.fn(),
  clearTrackerList: vi.fn(),
  setRecordDone: vi.fn(),
  getBudget: vi.fn(),
}));

const EXPENSES = { id: "d1", name: "Expenses", kind: "spending" as const, isDefault: true, count: 1, checklist: false };
const GROCERIES = { id: "g1", name: "Groceries", kind: "spending" as const, isDefault: false, count: 3, checklist: false };
const GYM = { id: "w1", name: "Gym", kind: "workout" as const, isDefault: false, count: 2, checklist: false };
const SHOP = { id: "c1", name: "Shopping", kind: "spending" as const, isDefault: false, count: 2, checklist: true };

const row = { id: "r1", amount: "450", unit: "", category: "lunch", entryDate: "2026-12-05" };
const listOf = (...items: (typeof row)[]) => ({ items, total: items.length, matched: items.length });
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;

function open(onLogout = vi.fn()) {
  render(
    <MemoryRouter initialEntries={["/expenses"]}>
      <ExpensePage displayName="Asha" onLogout={onLogout} />
    </MemoryRouter>,
  );
  return onLogout;
}

const field = (name: string) => screen.getByLabelText(name) as HTMLInputElement;
const type = (name: string, value: string) => fireEvent.change(field(name), { target: { value } });
const saveButton = () => screen.getByRole("button", { name: /^Save( changes)?$/ }) as HTMLButtonElement;

const newList = () => fireEvent.click(screen.getByRole("button", { name: "New list" }));
const listMenu = () => fireEvent.click(screen.getByRole("button", { name: "List actions" }));

async function ready() {
  await waitFor(() => expect(api.getRecords).toHaveBeenCalled());
  await screen.findByRole("button", { name: "Edit" });
}

beforeEach(() => {
  vi.mocked(api.getTrackerLists).mockResolvedValue([EXPENSES, GROCERIES, GYM]);
  vi.mocked(api.createTrackerList).mockImplementation(async (name, kind, checklist) => ({ id: "n1", name, kind, isDefault: false, count: 0, checklist: !!checklist }));
  vi.mocked(api.setRecordDone).mockImplementation(async (id, done) => ({ ...row, id, done }));
  vi.mocked(api.renameTrackerList).mockImplementation(async (id, name) => ({ ...GROCERIES, id, name }));
  vi.mocked(api.deleteTrackerList).mockResolvedValue(undefined);
  vi.mocked(api.getBudget).mockRejectedValue(new api.NotFoundError());
  vi.mocked(api.getRecords).mockResolvedValue(listOf(row));
  vi.mocked(api.getRecordTotals).mockResolvedValue([{ category: "lunch", unit: "", total: "450", count: 1 }]);
  vi.mocked(api.getRecordUnits).mockResolvedValue(["km", "inr"]);
  vi.mocked(api.saveRecord).mockImplementation(async (id, record) => ({ id, ...record }));
  vi.mocked(api.deleteRecord).mockResolvedValue(undefined);
});

afterEach(() => {
  cleanup();
  window.localStorage.clear(); // the open list is remembered
  vi.restoreAllMocks();
  vi.resetAllMocks();
});

describe("ExpensePage", () => {
  it("the form starts on today and stops future days", async () => {
    open();
    await ready();

    expect(field("Date").value).toBe(localDate(new Date()));
    expect(field("Date").max).toBe(localDate(new Date()));
  });

  it("a unit that is not in the dropdown can still be typed", async () => {
    open();
    await ready();

    type("Unit", "other");
    type("Other unit", "pages");

    expect(field("Other unit").value).toBe("pages");
  });

  it("saving sends the typed unit and a browser-made uuid", async () => {
    open();
    await ready();

    type("Amount", "1,200");
    type("Unit", "other");
    type("Other unit", "Pages");
    type("Category", "Reading");
    fireEvent.click(saveButton());

    await waitFor(() => expect(api.saveRecord).toHaveBeenCalledTimes(1));
    const [id, record] = vi.mocked(api.saveRecord).mock.calls[0];

    expect(id).toMatch(UUID);
    expect(record).toEqual({ amount: "1200", unit: "pages", category: "reading", entryDate: localDate(new Date()), listId: "d1" });
  });

  it("save is disabled without a valid amount and a category", async () => {
    open();
    await ready();
    expect(saveButton().disabled).toBe(true);

    type("Category", "lunch");
    expect(saveButton().disabled).toBe(true);

    for (const bad of ["0", "-5", "1.234", "abc"]) {
      type("Amount", bad);
      expect(saveButton().disabled).toBe(true);
    }

    type("Amount", "450");
    expect(saveButton().disabled).toBe(false);

    type("Category", "   ");
    expect(saveButton().disabled).toBe(true);
  });

  it("a double click saves once", async () => {
    vi.mocked(api.saveRecord).mockReturnValue(new Promise(() => {}));
    open();
    await ready();

    type("Amount", "450");
    type("Category", "lunch");
    fireEvent.click(saveButton());
    fireEvent.click(saveButton());

    expect(api.saveRecord).toHaveBeenCalledTimes(1);
  });

  it("totals shown are the server's numbers", async () => {
    // the month breakdown (limit 1000) adds its own records; the Totals card never does
    vi.mocked(api.getRecords).mockImplementation(async (options) =>
      options.limit === 1000 ? listOf() : listOf(row, { ...row, id: "r2", amount: "200" }),
    );
    vi.mocked(api.getRecordTotals).mockResolvedValue([{ category: "food", unit: "inr", total: "1250.50", count: 3 }]);
    open();

    expect((await screen.findAllByText(/1,250\.5/)).length).toBeGreaterThan(0); // in Total and in the category line
    expect(screen.queryByText(/650/)).toBeNull(); // 450 + 200 is not worked out in the browser
  });

  it("choosing this month asks for that range", async () => {
    open();
    await ready();
    vi.mocked(api.getRecords).mockClear();
    vi.mocked(api.getRecordTotals).mockClear();

    fireEvent.click(screen.getByRole("button", { name: "This month" }));

    const { from, to } = dateRange("month", new Date());

    await waitFor(() => expect(api.getRecordTotals).toHaveBeenCalled());
    expect(vi.mocked(api.getRecordTotals).mock.calls.at(-1)![0]).toMatchObject({ from, to });
    expect(vi.mocked(api.getRecords).mock.calls.filter(([options]) => options.limit === 200).at(-1)![0]).toMatchObject({ from, to });
  });

  it("editing fills the form and saves the same id", async () => {
    open();
    await ready();

    fireEvent.click(screen.getByRole("button", { name: "Edit" }));

    expect(field("Amount").value).toBe("450");
    expect(field("Category").value).toBe("lunch");
    expect(field("Date").value).toBe("2026-12-05");

    type("Amount", "500");
    fireEvent.click(saveButton());

    await waitFor(() => expect(api.saveRecord).toHaveBeenCalled());
    expect(api.saveRecord).toHaveBeenCalledWith("r1", {
      amount: "500", unit: "", category: "lunch", entryDate: "2026-12-05", listId: "d1",
    });
  });

  it("delete asks first and removes the row", async () => {
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
    open();
    await ready();

    fireEvent.click(screen.getByRole("button", { name: "Delete" }));
    expect(api.deleteRecord).not.toHaveBeenCalled();

    confirm.mockReturnValue(true);
    vi.mocked(api.getRecords).mockResolvedValue(listOf());
    fireEvent.click(screen.getByRole("button", { name: "Delete" }));

    await waitFor(() => expect(api.deleteRecord).toHaveBeenCalledWith("r1"));
    await waitFor(() => expect(screen.queryByRole("button", { name: "Delete" })).toBeNull());
  });

  it("a server error shows its reason", async () => {
    vi.mocked(api.saveRecord).mockRejectedValue(new Error("You can keep at most 5000 records."));
    open();
    await ready();

    type("Amount", "450");
    type("Category", "lunch");
    fireEvent.click(saveButton());

    expect((await screen.findByRole("alert")).textContent).toContain("You can keep at most 5000 records.");
    expect(saveButton().disabled).toBe(false);
  });

  it("signed out goes to login", async () => {
    vi.mocked(api.getRecords).mockRejectedValue(new api.UnauthorizedError());
    const onLogout = open();

    await waitFor(() => expect(onLogout).toHaveBeenCalled());
  });

  // ---------- Lists ----------

  it("shows every list as a tab with its record count and starts on the default one", async () => {
    open();
    await ready();

    const tabs = screen.getAllByRole("button", { name: /\(\d+\)$/ });

    expect(tabs.map((tab) => tab.textContent)).toEqual(["Expenses (1)", "Groceries (3)", "Gym (2)"]);
    expect(tabs[0].getAttribute("aria-pressed")).toBe("true");
    expect(vi.mocked(api.getRecords).mock.calls[0][0]).toMatchObject({ listId: "d1" });
    expect(screen.getByRole("heading", { level: 2, name: "Expenses" })).toBeTruthy();
  });

  it("choosing a list loads its records and totals and shows its title", async () => {
    open();
    await ready();
    vi.mocked(api.getRecords).mockClear();
    vi.mocked(api.getRecordTotals).mockClear();

    fireEvent.click(screen.getByRole("button", { name: "Groceries (3)" }));

    await waitFor(() => expect(api.getRecordTotals).toHaveBeenCalled());
    expect(vi.mocked(api.getRecordTotals).mock.calls.at(-1)![0]).toMatchObject({ listId: "g1" });
    expect(vi.mocked(api.getRecords).mock.calls.at(-1)![0]).toMatchObject({ listId: "g1" });
    expect(screen.getByRole("heading", { level: 2, name: "Groceries" })).toBeTruthy();
  });

  it("a new record is saved into the chosen list", async () => {
    open();
    await ready();
    fireEvent.click(screen.getByRole("button", { name: "Groceries (3)" }));
    await waitFor(() => expect(screen.getByRole("heading", { level: 2, name: "Groceries" })).toBeTruthy());

    type("Amount", "60");
    type("Category", "milk");
    fireEvent.click(saveButton());

    await waitFor(() => expect(api.saveRecord).toHaveBeenCalled());
    expect(vi.mocked(api.saveRecord).mock.calls[0][1]).toMatchObject({ category: "milk", listId: "g1" });
  });

  it("creating a list sends its name and kind and opens it", async () => {
    open();
    await ready();

    newList();
    fireEvent.change(screen.getByLabelText("New list name"), { target: { value: "  Books " } });
    fireEvent.change(screen.getByLabelText("List type"), { target: { value: "workout" } });
    fireEvent.click(screen.getByRole("button", { name: "Create list" }));

    await waitFor(() => expect(api.createTrackerList).toHaveBeenCalledWith("Books", "workout"));
    expect(await screen.findByRole("heading", { level: 2, name: "Books" })).toBeTruthy();
    expect(screen.queryByLabelText("New list name")).toBeNull(); // the form closes once the list is made
  });

  it("create needs a name and shows the server's reason when it fails", async () => {
    vi.mocked(api.createTrackerList).mockRejectedValue(new Error("You already have a list with that name."));
    open();
    await ready();

    newList();
    expect((screen.getByRole("button", { name: "Create list" }) as HTMLButtonElement).disabled).toBe(true);

    fireEvent.change(screen.getByLabelText("New list name"), { target: { value: "Groceries" } });
    fireEvent.click(screen.getByRole("button", { name: "Create list" }));

    expect((await screen.findByRole("alert")).textContent).toContain("You already have a list with that name.");
    expect((screen.getByLabelText("New list name") as HTMLInputElement).value).toBe("Groceries");
  });

  it("renames the open list", async () => {
    open();
    await ready();
    fireEvent.click(screen.getByRole("button", { name: "Groceries (3)" }));
    await screen.findByRole("heading", { level: 2, name: "Groceries" });

    listMenu();
    fireEvent.click(screen.getByRole("button", { name: "Rename list" }));
    fireEvent.change(screen.getByLabelText("List name"), { target: { value: "Food shop" } });
    fireEvent.click(screen.getByRole("button", { name: "Save name" }));

    await waitFor(() => expect(api.renameTrackerList).toHaveBeenCalledWith("g1", "Food shop"));
    expect(await screen.findByRole("heading", { level: 2, name: "Food shop" })).toBeTruthy();
  });

  it("deleting a list asks first, says its records go too, and goes back to the default list", async () => {
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
    open();
    await ready();
    fireEvent.click(screen.getByRole("button", { name: "Groceries (3)" }));
    await screen.findByRole("heading", { level: 2, name: "Groceries" });

    listMenu();
    fireEvent.click(screen.getByRole("button", { name: "Delete list" }));
    expect(api.deleteTrackerList).not.toHaveBeenCalled();
    expect(confirm.mock.calls[0][0]).toMatch(/Groceries/);
    expect(confirm.mock.calls[0][0]).toMatch(/records/);

    confirm.mockReturnValue(true);
    vi.mocked(api.getTrackerLists).mockResolvedValue([EXPENSES, GYM]);
    listMenu();
    fireEvent.click(screen.getByRole("button", { name: "Delete list" }));

    await waitFor(() => expect(api.deleteTrackerList).toHaveBeenCalledWith("g1"));
    expect(await screen.findByRole("heading", { level: 2, name: "Expenses" })).toBeTruthy();
  });

  it("the default list can be deleted too", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    open();
    await ready();

    listMenu();
    fireEvent.click(screen.getByRole("button", { name: "Delete list" }));

    await waitFor(() => expect(api.deleteTrackerList).toHaveBeenCalledWith("d1"));
  });

  it("deletes all records after asking, and keeps the list", async () => {
    const asked = vi.spyOn(window, "confirm").mockReturnValue(true);
    vi.mocked(api.clearTrackerList).mockResolvedValue(undefined);
    open();
    await ready();

    listMenu();
    fireEvent.click(screen.getByRole("button", { name: "Delete all records" }));

    await waitFor(() => expect(api.clearTrackerList).toHaveBeenCalledWith("d1"));
    expect(asked.mock.calls[0][0]).toContain("1 record");
    expect(api.deleteTrackerList).not.toHaveBeenCalled();
  });

  it("the headline total adds the server's totals per unit", async () => {
    vi.mocked(api.getRecordTotals).mockResolvedValue([
      { category: "lunch", unit: "inr", total: "450", count: 1 },
      { category: "coffee", unit: "inr", total: "50.5", count: 2 },
      { category: "ran", unit: "km", total: "5", count: 1 },
    ]);
    open();
    await ready();

    const headline = await screen.findByLabelText("Total of this list");

    expect(headline.textContent).toContain("500.5 inr");
    expect(headline.textContent).toContain("5 km");
  });

  it("a spending list shows a breakdown by month from its last twelve months", async () => {
    vi.mocked(api.getRecords).mockImplementation(async (options) =>
      options.limit === 1000
        ? listOf(
            { ...row, id: "a", amount: "450", entryDate: "2026-12-05", unit: "inr" },
            { ...row, id: "b", amount: "300.5", entryDate: "2026-12-20", unit: "inr" },
            { ...row, id: "c", amount: "60", entryDate: "2026-11-02", unit: "inr" },
          )
        : listOf(row),
    );
    open();
    await ready();

    const months = await screen.findByLabelText("By month");

    expect(months.textContent).toContain("750.5 inr");
    expect(months.textContent).toContain("60 inr");
    const call = vi.mocked(api.getRecords).mock.calls.find(([options]) => options.limit === 1000)![0];
    expect(call).toMatchObject({ listId: "d1" });
    expect(call.from).toMatch(/^\d{4}-\d{2}-01$/);
  });

  it("a workout list has no month breakdown of money", async () => {
    open();
    await ready();
    fireEvent.click(screen.getByRole("button", { name: "Gym (2)" }));
    await screen.findByRole("heading", { level: 2, name: "Gym" });

    expect(screen.queryByLabelText("By month")).toBeNull();
    expect(screen.getByText("Workout list")).toBeTruthy();
  });

  // ---------- Workout lists ----------

  const bench = { id: "b1", amount: "0", unit: "", category: "bench press", entryDate: "2026-12-05", sets: 3, reps: 10, weight: "40", weightUnit: "kg" };
  const jog = { id: "b2", amount: "5", unit: "km", category: "ran", entryDate: "2026-12-04", minutes: 28 };

  async function openGym() {
    vi.mocked(api.getRecords).mockImplementation(async (options) =>
      options.listId === "w1" ? listOf(bench, jog) : listOf(row),
    );
    open();
    await ready();
    fireEvent.click(screen.getByRole("button", { name: "Gym (2)" }));
    await screen.findByRole("heading", { level: 2, name: "Gym" });
    await screen.findByText("3 x 10 at 40 kg");
  }

  it("a workout list shows its training overview instead of money totals", async () => {
    await openGym();

    expect(screen.getByRole("heading", { name: "Your training" })).toBeTruthy();
    expect(screen.queryByLabelText("Total of this list")).toBeNull();
    expect(screen.queryByLabelText("Totals")).toBeNull();
    expect(screen.queryByLabelText("By month")).toBeNull();
  });

  it("an ordinary list has no training overview and keeps its totals", async () => {
    open();
    await ready();

    expect(screen.queryByRole("heading", { name: "Your training" })).toBeNull();
    expect(screen.getByLabelText("Total of this list")).toBeTruthy();
    expect(screen.getByLabelText("Totals")).toBeTruthy();
  });

  it("reads the last twelve months of the workout list for the overview", async () => {
    await openGym();

    const wanted = vi.mocked(api.getRecords).mock.calls.map((call) => call[0]).filter((o) => o.listId === "w1" && o.from);

    expect(wanted.length).toBeGreaterThan(0);
    expect(wanted[wanted.length - 1].limit).toBe(1000);
  });

  it("each workout reads like a log line instead of an amount of 0", async () => {
    await openGym();

    expect(screen.getByText("3 x 10 at 40 kg")).toBeTruthy();
    expect(screen.getByText("5 km, 28 min")).toBeTruthy();
    expect(screen.queryByText("0")).toBeNull();
  });

  it("the form in a workout list has the workout fields", async () => {
    await openGym();

    for (const name of ["Sets", "Reps", "Weight", "Weight unit", "Minutes", "Distance (optional)"]) {
      expect(screen.getByLabelText(name)).toBeTruthy();
    }
  });

  it("saves a workout into the open list with its details", async () => {
    await openGym();

    type("Category", "squat");
    type("Sets", "4");
    type("Reps", "8");
    type("Weight", "60");
    type("Weight unit", "kg");
    fireEvent.click(saveButton());

    await waitFor(() => expect(api.saveRecord).toHaveBeenCalled());
    expect(vi.mocked(api.saveRecord).mock.calls[0][0]).toMatch(UUID);
    expect(vi.mocked(api.saveRecord).mock.calls[0][1]).toMatchObject({
      amount: "0", unit: "", category: "squat", sets: 4, reps: 8, weight: "60", weightUnit: "kg", listId: "w1",
    });
  });

  it("editing a workout fills its details", async () => {
    await openGym();

    fireEvent.click(screen.getAllByRole("button", { name: "Edit" })[0]);

    expect(field("Sets").value).toBe("3");
    expect(field("Reps").value).toBe("10");
    expect(field("Weight").value).toBe("40");
    expect(field("Weight unit").value).toBe("kg");
  });

  it("clicking a day on the calendar shows just that day's workouts", async () => {
    const day = localDate(new Date());
    const todays = { ...bench, id: "b3", entryDate: day };
    vi.mocked(api.getRecords).mockImplementation(async (options) =>
      options.listId === "w1" ? listOf(todays) : listOf(row),
    );
    open();
    await ready();
    fireEvent.click(screen.getByRole("button", { name: "Gym (2)" }));
    await screen.findByText("3 x 10 at 40 kg");

    fireEvent.click(await screen.findByRole("button", { name: readableDate(day) + ", 1 workout" }));

    expect(field("From").value).toBe(day);
    expect(field("To").value).toBe(day);
  });

  it("the weekly goal is kept for that list", async () => {
    window.localStorage.clear();
    await openGym();

    fireEvent.change(screen.getByLabelText("Weekly goal (days)"), { target: { value: "5" } });

    expect((screen.getByLabelText("Weekly goal (days)") as HTMLSelectElement).value).toBe("5");
    expect(window.localStorage.getItem("workout-goal:w1")).toBe("5");

    cleanup();
    window.localStorage.removeItem("expense-list"); // start from the default list again
    await openGym();

    expect((screen.getByLabelText("Weekly goal (days)") as HTMLSelectElement).value).toBe("5");
  });

  it("the weekly goal starts at 3 days, and a bad stored value is ignored", async () => {
    window.localStorage.setItem("workout-goal:w1", "banana");
    await openGym();

    expect((screen.getByLabelText("Weekly goal (days)") as HTMLSelectElement).value).toBe("3");
  });

  it("a failed read of the overview shows a plain message and keeps the page", async () => {
    vi.mocked(api.getRecords).mockImplementation(async (options) => {
      if (options.listId === "w1" && options.from && options.limit === 1000) throw new Error("boom");
      return options.listId === "w1" ? listOf(bench, jog) : listOf(row);
    });
    open();
    await ready();
    fireEvent.click(screen.getByRole("button", { name: "Gym (2)" }));

    expect(await screen.findByText("Could not load your records. Please try again.")).toBeTruthy();
  });

  // ---------- Checklist lists ----------

  const milk = { ...row, id: "m1", amount: "60", category: "milk" };
  const bread = { ...row, id: "m2", amount: "0", category: "bread", done: true };

  async function openShopping() {
    vi.mocked(api.getTrackerLists).mockResolvedValue([EXPENSES, SHOP]);
    vi.mocked(api.getRecords).mockImplementation(async (options) =>
      options.listId === "c1" ? listOf(milk, bread) : listOf(row),
    );
    open();
    await ready();
    fireEvent.click(screen.getByRole("button", { name: "Shopping (2)" }));
    await screen.findByRole("heading", { level: 2, name: "Shopping" });
    await screen.findByRole("checkbox", { name: "Mark milk as bought" });
  }

  it("a checklist list shows a tick for every item, with the ones already bought ticked", async () => {
    await openShopping();

    expect((screen.getByRole("checkbox", { name: "Mark milk as bought" }) as HTMLInputElement).checked).toBe(false);
    expect((screen.getByRole("checkbox", { name: "Mark bread as bought" }) as HTMLInputElement).checked).toBe(true);
    expect(screen.getByText("Bought 1 of 2")).toBeTruthy();
  });

  it("an ordinary spending list has no ticks", async () => {
    open();
    await ready();

    expect(screen.queryByRole("checkbox", { name: /^Mark / })).toBeNull(); // the create form has its own checkbox
    expect(screen.queryByText(/^Bought \d+ of/)).toBeNull();
  });

  it("ticking an item marks it bought on the server", async () => {
    await openShopping();

    fireEvent.click(screen.getByRole("checkbox", { name: "Mark milk as bought" }));

    await waitFor(() => expect(api.setRecordDone).toHaveBeenCalledWith("m1", true));
    expect((screen.getByRole("checkbox", { name: "Mark milk as bought" }) as HTMLInputElement).checked).toBe(true);
    expect(screen.getByText("Bought 2 of 2")).toBeTruthy();
  });

  it("unticking marks it not bought", async () => {
    await openShopping();

    fireEvent.click(screen.getByRole("checkbox", { name: "Mark bread as bought" }));

    await waitFor(() => expect(api.setRecordDone).toHaveBeenCalledWith("m2", false));
    expect(screen.getByText("Bought 0 of 2")).toBeTruthy();
  });

  it("a failed tick goes back and shows the reason", async () => {
    vi.mocked(api.setRecordDone).mockRejectedValue(new Error("Record not found."));
    await openShopping();

    fireEvent.click(screen.getByRole("checkbox", { name: "Mark milk as bought" }));

    expect((await screen.findByRole("alert")).textContent).toContain("Record not found.");
    expect((screen.getByRole("checkbox", { name: "Mark milk as bought" }) as HTMLInputElement).checked).toBe(false);
  });

  it("an item with no price yet says so instead of showing 0", async () => {
    await openShopping();

    expect(screen.getAllByText("no price yet").length).toBe(1);
    expect(screen.queryByText("0")).toBeNull();
  });

  it("the form in a checklist list has an optional price and saves 0 when it is left empty", async () => {
    await openShopping();

    expect(screen.getByLabelText("Price (optional)")).toBeTruthy();
    type("Category", "eggs");
    expect(saveButton().disabled).toBe(false);
    fireEvent.click(saveButton());

    await waitFor(() => expect(api.saveRecord).toHaveBeenCalled());
    expect(vi.mocked(api.saveRecord).mock.calls[0][1]).toMatchObject({ amount: "0", category: "eggs", listId: "c1" });
  });

  it("an ordinary list still needs an amount", async () => {
    open();
    await ready();

    expect(screen.queryByLabelText("Price (optional)")).toBeNull();
    type("Category", "eggs");
    expect(saveButton().disabled).toBe(true);
  });

  it("a spending list can be created as a checklist, a workout list cannot", async () => {
    open();
    await ready();

    newList();
    const tick = () => screen.queryByLabelText("Checklist: tick items off as bought") as HTMLInputElement | null;

    expect(tick()).toBeTruthy();
    fireEvent.change(screen.getByLabelText("New list name"), { target: { value: "Shop" } });
    fireEvent.click(tick()!);
    fireEvent.click(screen.getByRole("button", { name: "Create list" }));

    await waitFor(() => expect(api.createTrackerList).toHaveBeenCalledWith("Shop", "spending", true));
    await waitFor(() => expect(tick()).toBeNull()); // the form closed

    newList();
    fireEvent.change(screen.getByLabelText("List type"), { target: { value: "workout" } });
    expect(tick()).toBeNull();
  });
});

describe("ExpensePage: switching lists and editing", () => {
  const openList = (name: string) => fireEvent.click(screen.getByRole("button", { name: (label) => label.startsWith(name + " (") }));

  it("closes an unfinished rename when another list is opened", async () => {
    open();
    await ready();
    listMenu();
    fireEvent.click(screen.getByRole("button", { name: "Rename list" }));
    type("List name", "Food");

    openList("Groceries");

    expect(screen.queryByLabelText("List name")).toBeNull();
    expect(api.renameTrackerList).not.toHaveBeenCalled();
  });

  it("starts another list with no filters", async () => {
    open();
    await ready();
    type("Filter by category", "lunch");
    type("From", "2026-12-01");
    type("To", "2026-12-02");

    openList("Groceries");

    expect(field("Filter by category").value).toBe("");
    expect(field("From").value).toBe("");
    expect(field("To").value).toBe("");
    await waitFor(() =>
      expect(api.getRecords).toHaveBeenCalledWith({ from: undefined, to: undefined, category: undefined, limit: 200, listId: "g1" }));
  });

  it("Edit brings the form into view and focuses it", async () => {
    const scrolled = vi.fn();
    Element.prototype.scrollIntoView = scrolled;
    open();
    await ready();

    fireEvent.click(screen.getByRole("button", { name: "Edit" }));

    expect(document.activeElement).toBe(field("Amount"));
    expect(scrolled).toHaveBeenCalled();
  });
});

describe("ExpensePage: finding your way back", () => {
  const openAt = (url: string) =>
    render(
      <MemoryRouter initialEntries={[url]}>
        <ExpensePage displayName="Asha" onLogout={vi.fn()} />
      </MemoryRouter>,
    );
  const heading = (name: string) => screen.findByRole("heading", { name });

  it("reopens the list that was open last", async () => {
    open();
    await ready();
    fireEvent.click(screen.getByRole("button", { name: (label) => label.startsWith("Groceries (") }));
    cleanup();

    open();

    expect(await heading("Groceries")).toBeTruthy();
  });

  it("opens the list named in the link", async () => {
    openAt("/expenses?list=g1");

    expect(await heading("Groceries")).toBeTruthy();
  });

  it("falls back to the default when that list is gone", async () => {
    openAt("/expenses?list=deleted");

    expect(await heading("Expenses")).toBeTruthy();
  });

  it("offers to try again after a failed load", async () => {
    vi.mocked(api.getRecords).mockRejectedValue(new Error("down"));
    vi.mocked(api.getRecordTotals).mockRejectedValue(new Error("down"));
    open();
    const retry = await screen.findByRole("button", { name: "Try again" });
    expect(screen.queryByText("Loading…")).toBeNull();

    vi.mocked(api.getRecords).mockResolvedValue(listOf(row));
    vi.mocked(api.getRecordTotals).mockResolvedValue([]);
    fireEvent.click(retry);

    expect(await screen.findByRole("button", { name: "Edit" })).toBeTruthy();
  });
});

describe("ExpensePage: currency dropdown", () => {
  const values = () => [...(screen.getByLabelText("Unit") as HTMLSelectElement).options].map((o) => o.value);

  it("offers no unit, past units and the world's currencies on a spending list", async () => {
    open();
    await ready();

    const unit = screen.getByLabelText("Unit") as HTMLSelectElement;

    expect(unit.tagName).toBe("SELECT");
    expect(unit.value).toBe("");
    expect(unit.options[0].textContent).toBe("No unit");
    expect(values()).toEqual(expect.arrayContaining(["km", "rs", "inr", "npr", "usd", "eur", "gbp", "jpy", "zar", "brl"]));
    expect(values().length).toBeGreaterThan(100);
    expect(new Set(values()).size).toBe(values().length);
  });

  it("saves the chosen currency", async () => {
    open();
    await ready();
    type("Amount", "20");
    type("Category", "tea");
    type("Unit", "npr");

    fireEvent.click(saveButton());

    await waitFor(() => expect(api.saveRecord).toHaveBeenCalled());
    expect(vi.mocked(api.saveRecord).mock.calls[0][1].unit).toBe("npr");
  });

  it("keeps free text on a workout list", async () => {
    open();
    await ready();

    fireEvent.click(screen.getByRole("button", { name: "Gym (2)" }));

    expect(field("Unit").tagName).toBe("INPUT");
  });
});

describe("ExpensePage: the redesigned controls", () => {
  it("Clear filters resets every filter and is hidden when there are none", async () => {
    open();
    await ready();
    expect(screen.queryByRole("button", { name: "Clear filters" })).toBeNull();
    type("Filter by category", "lunch");
    type("From", "2026-12-01");

    fireEvent.click(screen.getByRole("button", { name: "Clear filters" }));

    expect(field("Filter by category").value).toBe("");
    expect(field("From").value).toBe("");
    expect(screen.queryByRole("button", { name: "Clear filters" })).toBeNull();
  });

  it("Escape closes the list actions menu", async () => {
    open();
    await ready();
    listMenu();

    fireEvent.keyDown(screen.getByRole("button", { name: "Rename list" }), { key: "Escape" });

    expect(screen.queryByRole("button", { name: "Rename list" })).toBeNull();
  });
});

describe("ExpensePage: the budget of a list", () => {
  const BUDGET = {
    list_id: "d1", list_name: "Expenses", checklist: false, budget: "5000", unit: "rs", spent: "300", planned: "0",
    remaining: "4700", over: false, skipped: 0, missing: [], converted: [], items: [],
    as_of: "2026-12-14T10:00:00+00:00", sentence: "Expenses: 4,700 rs left of 5,000 rs.",
  };

  it("shows where the budget of the open list stands", async () => {
    vi.mocked(api.getBudget).mockResolvedValue(BUDGET);
    open();
    await ready();

    const region = await screen.findByRole("region", { name: "Budget for Expenses" });

    expect(vi.mocked(api.getBudget)).toHaveBeenCalledWith("d1");
    expect(region.textContent).toContain("Expenses: 4,700 rs left of 5,000 rs.");
    expect(region.textContent).toContain("5,000 rs");
    expect(region.textContent).toContain("300 rs");
    expect(region.textContent).toContain("Left");
    expect(screen.getByRole("progressbar", { name: "Budget used" }).getAttribute("aria-valuenow")).toBe("6");
  });

  it("says over by when the list is over its budget", async () => {
    vi.mocked(api.getBudget).mockResolvedValue({ ...BUDGET, spent: "5300", remaining: "-300", over: true, sentence: "Expenses is over budget by 300 rs." });
    open();
    await ready();

    const region = await screen.findByRole("region", { name: "Budget for Expenses" });

    expect(region.textContent).toContain("Over by");
    expect(region.textContent).toContain("300 rs");
    expect(region.className).toContain("is-over");
    expect(region.querySelector(".budget-card-alert")?.textContent).toContain("Over budget by 300 rs");
    expect(screen.getByRole("progressbar", { name: "Budget used" }).getAttribute("aria-valuenow")).toBe("100");
  });

  it("shows nothing for a list with no budget, and the page still works", async () => {
    open();
    await ready();

    expect(screen.queryByRole("region", { name: /^Budget for/ })).toBeNull();
    expect(screen.getByRole("button", { name: "Edit" })).toBeTruthy();
  });

  it("shows nothing when the budget cannot be read, and the page still works", async () => {
    vi.mocked(api.getBudget).mockRejectedValue(new Error("busy"));
    open();
    await ready();

    expect(screen.queryByRole("region", { name: /^Budget for/ })).toBeNull();
    expect(screen.queryByText("Could not load your records. Please try again.")).toBeNull();
  });

  it("looks at the budget again when the window gets focus", async () => {
    vi.mocked(api.getBudget).mockResolvedValue(BUDGET);
    open();
    await ready();
    await screen.findByRole("region", { name: "Budget for Expenses" });
    vi.mocked(api.getBudget).mockResolvedValue({ ...BUDGET, spent: "1000", remaining: "4000", sentence: "Expenses: 4,000 rs left of 5,000 rs." });

    fireEvent.focus(window);

    await waitFor(() => expect(screen.getByRole("region", { name: "Budget for Expenses" }).textContent).toContain("4,000 rs left"));
  });
});
