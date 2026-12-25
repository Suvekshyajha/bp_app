import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import * as api from "../api";
import type { BudgetCardData, ExpenseRecord, JournalDay, TrackerList } from "../types";
import { trackerChanged } from "../services/trackerChanges";
import { useInsightsData, windowFor } from "./useInsightsData";

vi.mock("../api", async (original) => ({
  ...(await original<typeof import("../api")>()),
  getTrackerLists: vi.fn(),
  getRecords: vi.fn(),
  getJournalDays: vi.fn(),
  getBudget: vi.fn(),
}));

const DECEMBER = { year: 2026, month: 11 };
const NOVEMBER = { year: 2026, month: 10 };

const list = (id: string, kind: "spending" | "workout" = "spending"): TrackerList => ({
  id, name: id, kind, isDefault: false, count: 0, checklist: false,
});
const record: ExpenseRecord = { id: "r1", amount: "60", unit: "rs", category: "coffee", entryDate: "2026-12-05", listId: "s1" };
const day: JournalDay = { date: "2026-12-05", count: 1, mood: 4 };
const budget = (id: string): BudgetCardData => ({ list_id: id, budget: "5000" }) as BudgetCardData;

const deferred = <T,>() => {
  let resolve: (value: T) => void = () => undefined;
  const promise = new Promise<T>((done) => (resolve = done));
  return { promise, resolve };
};

beforeEach(() => {
  vi.mocked(api.getTrackerLists).mockReset().mockResolvedValue([list("s1"), list("w1", "workout")]);
  vi.mocked(api.getRecords).mockReset().mockResolvedValue({ items: [record], total: 1, matched: 1 });
  vi.mocked(api.getJournalDays).mockReset().mockResolvedValue([day]);
  vi.mocked(api.getBudget).mockReset().mockResolvedValue(budget("s1"));
});

afterEach(cleanup);

describe("windowFor", () => {
  it("is the 90 days ending on the last day of the month", () => {
    expect(windowFor(DECEMBER)).toEqual({ from: "2026-10-03", to: "2026-12-31" });
    expect(windowFor({ year: 2028, month: 1 })).toEqual({ from: "2027-12-02", to: "2028-02-29" }); // a leap year
  });

  it("always reaches back past the start of the month before", () => {
    for (let month = 0; month < 12; month++) {
      const { from } = windowFor({ year: 2026, month });
      const previousStart = new Date(2026, month - 1, 1);
      const label = `${previousStart.getFullYear()}-${String(previousStart.getMonth() + 1).padStart(2, "0")}-01`;

      expect(from <= label).toBe(true);
    }
  });
});

describe("useInsightsData", () => {
  it("loads the lists, the records window and the journal days for the month", async () => {
    const { result } = renderHook(() => useInsightsData(DECEMBER, vi.fn()));

    expect(result.current.records.status).toBe("loading");
    await waitFor(() => expect(result.current.records.status).toBe("ready"));
    await waitFor(() => expect(result.current.days.status).toBe("ready"));

    expect(api.getRecords).toHaveBeenCalledWith({ from: "2026-10-03", to: "2026-12-31", limit: 1000 });
    expect(api.getJournalDays).toHaveBeenCalledWith("2026-10-03", "2026-12-31");
    expect(result.current.records).toEqual({
      status: "ready", data: { items: [record], capped: false, from: "2026-10-03", to: "2026-12-31" },
    });
    expect(result.current.days).toEqual({ status: "ready", data: [day] });
    expect(result.current.lists.status).toBe("ready");
  });

  it("is capped when the server matched more records than it returned", async () => {
    vi.mocked(api.getRecords).mockResolvedValue({ items: [record], total: 1500, matched: 1500 });
    const { result } = renderHook(() => useInsightsData(DECEMBER, vi.fn()));

    await waitFor(() => expect(result.current.records.status).toBe("ready"));

    expect(result.current.records.status === "ready" && result.current.records.data.capped).toBe(true);
  });

  it("a failing source leaves the others ready", async () => {
    vi.mocked(api.getRecords).mockRejectedValue(new Error("503"));
    const { result } = renderHook(() => useInsightsData(DECEMBER, vi.fn()));

    await waitFor(() => expect(result.current.records.status).toBe("error"));
    await waitFor(() => expect(result.current.lists.status).toBe("ready"));
    await waitFor(() => expect(result.current.days.status).toBe("ready"));
  });

  it("an unauthorized answer calls onLogout", async () => {
    vi.mocked(api.getJournalDays).mockRejectedValue(new api.UnauthorizedError());
    const onLogout = vi.fn();
    renderHook(() => useInsightsData(DECEMBER, onLogout));

    await waitFor(() => expect(onLogout).toHaveBeenCalled());
  });

  it("an old slow answer for the previous month never replaces the new month", async () => {
    const slow = deferred<{ items: ExpenseRecord[]; total: number; matched: number }>();
    const fresh = { items: [{ ...record, id: "new" }], total: 1, matched: 1 };
    vi.mocked(api.getRecords).mockReturnValueOnce(slow.promise).mockResolvedValue(fresh);
    const { result, rerender } = renderHook(({ month }) => useInsightsData(month, vi.fn()), { initialProps: { month: NOVEMBER } });

    rerender({ month: DECEMBER });
    await waitFor(() => expect(result.current.records.status).toBe("ready"));
    await act(async () => slow.resolve({ items: [{ ...record, id: "old" }], total: 1, matched: 1 }));

    expect(result.current.records.status === "ready" && result.current.records.data.items[0].id).toBe("new");
  });

  it("asks for budgets only for spending lists, skips a list with none, and fails on any other error", async () => {
    vi.mocked(api.getTrackerLists).mockResolvedValue([list("s1"), list("s2"), list("w1", "workout")]);
    vi.mocked(api.getBudget).mockImplementation(async (id) => {
      if (id === "s2") throw new api.NotFoundError();
      return budget(id);
    });
    const { result } = renderHook(() => useInsightsData(DECEMBER, vi.fn()));

    await waitFor(() => expect(result.current.budgets.status).toBe("ready"));

    expect(api.getBudget).toHaveBeenCalledTimes(2);
    expect(api.getBudget).not.toHaveBeenCalledWith("w1");
    expect(result.current.budgets).toEqual({ status: "ready", data: [budget("s1")] });
  });

  it("budgets are an error when a budget call fails for another reason", async () => {
    vi.mocked(api.getBudget).mockRejectedValue(new Error("503"));
    const { result } = renderHook(() => useInsightsData(DECEMBER, vi.fn()));

    await waitFor(() => expect(result.current.budgets.status).toBe("error"));
  });

  it("budgets are an error when the lists could not be read", async () => {
    vi.mocked(api.getTrackerLists).mockRejectedValue(new Error("503"));
    const { result } = renderHook(() => useInsightsData(DECEMBER, vi.fn()));

    await waitFor(() => expect(result.current.lists.status).toBe("error"));
    expect(result.current.budgets.status).toBe("error");
  });

  it("reads everything again when the Tracker changed or the user comes back, and keeps what is shown meanwhile", async () => {
    const { result } = renderHook(() => useInsightsData(DECEMBER, vi.fn()));
    await waitFor(() => expect(result.current.budgets.status).toBe("ready"));
    const slow = deferred<{ items: ExpenseRecord[]; total: number; matched: number }>();
    vi.mocked(api.getRecords).mockReturnValueOnce(slow.promise);

    act(() => { trackerChanged(); trackerChanged(); });
    await waitFor(() => expect(api.getRecords).toHaveBeenCalledTimes(2)); // two changes, one read
    expect(result.current.records.status).toBe("ready");
    expect(result.current.budgets.status).toBe("ready");
    await act(async () => slow.resolve({ items: [record, { ...record, id: "r2" }], total: 2, matched: 2 }));
    expect(result.current.records.status === "ready" && result.current.records.data.items).toHaveLength(2);

    vi.mocked(api.getRecords).mockRejectedValueOnce(new Error("503"));
    act(() => void window.dispatchEvent(new Event("focus")));
    await waitFor(() => expect(api.getRecords).toHaveBeenCalledTimes(3));
    expect(result.current.records.status === "ready" && result.current.records.data.items).toHaveLength(2); // a failed look changes nothing
  });

  it("lists and budgets are not read again when only the month changes", async () => {
    const { result, rerender } = renderHook(({ month }) => useInsightsData(month, vi.fn()), { initialProps: { month: DECEMBER } });
    await waitFor(() => expect(result.current.budgets.status).toBe("ready"));

    rerender({ month: NOVEMBER });
    await waitFor(() => expect(api.getRecords).toHaveBeenCalledTimes(2));

    expect(api.getTrackerLists).toHaveBeenCalledTimes(1);
    expect(api.getBudget).toHaveBeenCalledTimes(1);
  });
});
