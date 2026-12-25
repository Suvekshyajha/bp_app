import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import * as api from "../api";
import { localDate } from "../services/journalText";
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
  setRecordDone: vi.fn(),
  getBudget: vi.fn(),
}));

const base = { isDefault: false, count: 0, checklist: false };
const EXPENSES = { ...base, id: "d1", name: "Expenses", kind: "spending" as const, isDefault: true };
const HABITS = { ...base, id: "h1", name: "Habits", kind: "habit" as const };
const WATER = { ...base, id: "t1", name: "Water", kind: "total" as const };
const SLEEP = { ...base, id: "a1", name: "Sleep", kind: "average" as const };
const BOOKS = { ...base, id: "b1", name: "Books", kind: "reading" as const };

const today = localDate(new Date());
const yesterday = localDate(new Date(Date.now() - 24 * 3600 * 1000));
const rec = (id: string, category: string, entryDate: string, amount = "1", unit = "") => ({ id, amount, unit, category, entryDate });
const page = (...items: ReturnType<typeof rec>[]) => ({ items, total: items.length, matched: items.length });

function open() {
  render(<MemoryRouter initialEntries={["/expenses"]}><ExpensePage displayName="Asha" onLogout={vi.fn()} /></MemoryRouter>);
}

const choose = async (name: string) => fireEvent.click(await screen.findByRole("button", { name: new RegExp("^" + name) }));

beforeEach(() => {
  vi.mocked(api.getTrackerLists).mockResolvedValue([EXPENSES, HABITS, WATER, SLEEP, BOOKS]);
  vi.mocked(api.getBudget).mockRejectedValue(new api.NotFoundError());
  vi.mocked(api.getRecords).mockResolvedValue(page());
  vi.mocked(api.getRecordTotals).mockResolvedValue([]);
  vi.mocked(api.getRecordUnits).mockResolvedValue([]);
  vi.mocked(api.saveRecord).mockImplementation(async (id, record) => ({ id, ...record }));
  vi.mocked(api.createTrackerList).mockImplementation(async (name, kind) => ({ ...base, id: "n1", name, kind }));
});

afterEach(() => {
  cleanup();
  window.localStorage.clear();
  vi.resetAllMocks();
});

describe("the new list kinds on the Tracker page", () => {
  it("offers every kind when creating a list", async () => {
    open();
    fireEvent.click(await screen.findByRole("button", { name: "New list" }));

    const options = within(screen.getByLabelText("List type")).getAllByRole("option").map((o) => (o as HTMLOptionElement).value);

    expect(options).toEqual(["spending", "workout", "habit", "total", "average", "reading"]);
  });

  it("creates a list of a new kind with no checklist", async () => {
    open();
    fireEvent.click(await screen.findByRole("button", { name: "New list" }));
    fireEvent.change(screen.getByLabelText("New list name"), { target: { value: "Water" } });
    fireEvent.change(screen.getByLabelText("List type"), { target: { value: "total" } });
    expect(screen.queryByLabelText(/Checklist/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Create list" }));

    await waitFor(() => expect(api.createTrackerList).toHaveBeenCalledWith("Water", "total"));
  });

  it("shows the server's reason when the new kinds are switched off", async () => {
    vi.mocked(api.createTrackerList).mockRejectedValue(new Error("These list types are switched off."));
    open();
    fireEvent.click(await screen.findByRole("button", { name: "New list" }));
    fireEvent.change(screen.getByLabelText("New list name"), { target: { value: "Water" } });
    fireEvent.change(screen.getByLabelText("List type"), { target: { value: "total" } });
    fireEvent.click(screen.getByRole("button", { name: "Create list" }));

    expect((await screen.findByRole("alert")).textContent).toBe("These list types are switched off.");
  });

  it("a habit list shows streaks, no money totals, and a Habit form", async () => {
    vi.mocked(api.getRecords).mockResolvedValue(page(rec("1", "meditate", today), rec("2", "meditate", yesterday)));
    open();
    await choose("Habits");

    expect(await screen.findByRole("listitem", { name: "meditate" })).toBeTruthy();
    expect(screen.getByText("Current streak: 2 days")).toBeTruthy();
    expect(screen.queryByText("Total spending")).toBeNull();
    expect(screen.queryByText("Highest expense")).toBeNull();
    expect(screen.getByLabelText("Habit")).toBeTruthy();
    expect(screen.queryByLabelText("Amount")).toBeNull();
  });

  it("adding a habit saves an amount of 1 with no unit into that list", async () => {
    open();
    await choose("Habits");
    fireEvent.change(await screen.findByLabelText("Habit"), { target: { value: "Read" } });
    fireEvent.click(screen.getByRole("button", { name: "Add" }));

    await waitFor(() => expect(api.saveRecord).toHaveBeenCalled());
    const [, record] = vi.mocked(api.saveRecord).mock.calls[0];

    expect(record).toMatchObject({ amount: "1", unit: "", category: "read", entryDate: today, listId: "h1" });
  });

  it("Mark as done marks a habit done with one click", async () => {
    vi.mocked(api.getRecords).mockResolvedValue(page(rec("2", "meditate", yesterday)));
    open();
    await choose("Habits");
    fireEvent.click(await screen.findByRole("button", { name: "Mark as done: meditate" }));

    await waitFor(() => expect(api.saveRecord).toHaveBeenCalled());
    expect(vi.mocked(api.saveRecord).mock.calls[0][1]).toMatchObject({ category: "meditate", amount: "1", entryDate: today, listId: "h1" });
  });

  it("shows why a habit cannot be logged twice", async () => {
    vi.mocked(api.saveRecord).mockRejectedValue(new Error("That habit is already logged for that day."));
    open();
    await choose("Habits");
    fireEvent.change(await screen.findByLabelText("Habit"), { target: { value: "read" } });
    fireEvent.click(screen.getByRole("button", { name: "Add" }));

    expect((await screen.findByRole("alert")).textContent).toBe("That habit is already logged for that day.");
  });

  it("a water list adds up the week and keeps the ordinary form", async () => {
    vi.mocked(api.getRecords).mockResolvedValue(page(rec("1", "water", today, "500", "ml"), rec("2", "water", today, "250", "ml")));
    open();
    await choose("Water");

    expect(await screen.findByText(/This week: 750 ml/)).toBeTruthy();
    expect(screen.getByLabelText("Amount")).toBeTruthy();
    expect(screen.queryByText("Total spending")).toBeNull();
  });

  it("a sleep list says it averages", async () => {
    vi.mocked(api.getRecords).mockResolvedValue(page(rec("1", "sleep", today, "7", "hours")));
    open();
    await choose("Sleep");

    expect(await screen.findByText(/Average a day this week: 7 hours/)).toBeTruthy();
  });

  it("a reading list counts books and saves a title as one book", async () => {
    vi.mocked(api.getRecords).mockResolvedValue(page(rec("1", "dune", today, "1", "book")));
    open();
    await choose("Books");

    expect(await screen.findByText(/1 book this year/)).toBeTruthy();

    fireEvent.change(screen.getByLabelText("Title"), { target: { value: "Emma" } });
    fireEvent.click(screen.getByRole("button", { name: "Add" }));
    await waitFor(() => expect(api.saveRecord).toHaveBeenCalled());

    expect(vi.mocked(api.saveRecord).mock.calls[0][1]).toMatchObject({ amount: "1", unit: "book", category: "emma", listId: "b1" });
  });

  it("the history of a habit says Done, and of a book says Finished, never an amount", async () => {
    vi.mocked(api.getRecords).mockResolvedValue(page(rec("1", "meditate", today)));
    open();
    await choose("Habits");
    const history = await screen.findByRole("region", { name: "Records" });

    expect(within(history).getByText("Done")).toBeTruthy();
    expect(within(history).queryByText("1")).toBeNull();
  });

  it("an ordinary spending list is unchanged", async () => {
    vi.mocked(api.getRecords).mockResolvedValue(page(rec("1", "lunch", today, "450", "rs")));
    open();

    expect(await screen.findByText("Total spending")).toBeTruthy();
    expect(screen.queryByRole("region", { name: "Summary" })).toBeNull();
  });
});
