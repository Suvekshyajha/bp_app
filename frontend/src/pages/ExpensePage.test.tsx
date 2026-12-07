import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import * as api from "../api";
import { dateRange, localDate } from "../services/journalText";
import { ExpensePage } from "./ExpensePage";

vi.mock("../api", async (original) => ({
  ...(await original<typeof import("../api")>()),
  getRecords: vi.fn(),
  saveRecord: vi.fn(),
  deleteRecord: vi.fn(),
  getRecordTotals: vi.fn(),
  getRecordUnits: vi.fn(),
}));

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

async function ready() {
  await waitFor(() => expect(api.getRecords).toHaveBeenCalled());
  await screen.findByRole("button", { name: "Edit" });
}

beforeEach(() => {
  vi.mocked(api.getRecords).mockResolvedValue(listOf(row));
  vi.mocked(api.getRecordTotals).mockResolvedValue([{ category: "lunch", unit: "", total: "450", count: 1 }]);
  vi.mocked(api.getRecordUnits).mockResolvedValue(["km", "inr"]);
  vi.mocked(api.saveRecord).mockImplementation(async (id, record) => ({ id, ...record }));
  vi.mocked(api.deleteRecord).mockResolvedValue(undefined);
});

afterEach(() => {
  cleanup();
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

  it("the unit field is free text and suggests past units", async () => {
    open();
    await ready();

    const unit = field("Unit");
    const options = [...document.querySelectorAll("datalist#expense-units option")].map((o) => o.getAttribute("value"));

    expect(unit.type).toBe("text");
    expect(unit.getAttribute("list")).toBe("expense-units");
    expect(options).toEqual(["km", "inr"]);

    type("Unit", "pages");
    expect(unit.value).toBe("pages");
  });

  it("saving sends the typed unit and a browser-made uuid", async () => {
    open();
    await ready();

    type("Amount", "1,200");
    type("Unit", "Pages");
    type("Category", "Reading");
    fireEvent.click(saveButton());

    await waitFor(() => expect(api.saveRecord).toHaveBeenCalledTimes(1));
    const [id, record] = vi.mocked(api.saveRecord).mock.calls[0];

    expect(id).toMatch(UUID);
    expect(record).toEqual({ amount: "1200", unit: "pages", category: "reading", entryDate: localDate(new Date()) });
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
    vi.mocked(api.getRecords).mockResolvedValue(listOf(row, { ...row, id: "r2", amount: "200" }));
    vi.mocked(api.getRecordTotals).mockResolvedValue([{ category: "food", unit: "inr", total: "1250.50", count: 3 }]);
    open();

    expect(await screen.findByText(/1,250\.5/)).toBeTruthy();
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
    expect(vi.mocked(api.getRecords).mock.calls.at(-1)![0]).toMatchObject({ from, to });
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
      amount: "500", unit: "", category: "lunch", entryDate: "2026-12-05",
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
});
