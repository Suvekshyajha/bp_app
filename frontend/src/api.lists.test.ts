import { afterEach, describe, expect, it, vi } from "vitest";
import {
  NotFoundError,
  createTrackerList,
  deleteTrackerList,
  getRecordTotals,
  getRecords,
  getTrackerLists,
  renameTrackerList,
  saveRecord,
  setRecordDone,
} from "./api";
import { API_BASE_URL } from "./config";

function mockFetch(status: number, body: unknown = {}) {
  const fetchMock = vi.fn().mockResolvedValue({
    ok: status >= 200 && status < 300,
    status,
    json: () => Promise.resolve(body),
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

afterEach(() => vi.unstubAllGlobals());

const SERVER = { id: "l1", name: "Groceries", kind: "spending", is_default: false, count: 2, checklist: false };
const LIST = { id: "l1", name: "Groceries", kind: "spending", isDefault: false, count: 2, checklist: false, spaceId: null };

describe("Tracker lists api", () => {
  it("gets the lists and maps is_default", async () => {
    const fetchMock = mockFetch(200, { lists: [SERVER] });

    expect(await getTrackerLists()).toEqual([LIST]);
    expect(fetchMock.mock.calls[0][0]).toBe(API_BASE_URL + "/api/records/lists");
    expect(fetchMock.mock.calls[0][1].credentials).toBe("include");
  });

  it("creates a list with a name and a kind", async () => {
    const fetchMock = mockFetch(201, SERVER);

    expect(await createTrackerList("Groceries", "spending")).toEqual(LIST);

    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe(API_BASE_URL + "/api/records/lists");
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body)).toEqual({ name: "Groceries", kind: "spending" });
  });

  it("renames and deletes a list by its id", async () => {
    const rename = mockFetch(200, { ...SERVER, name: "Food shop" });

    expect((await renameTrackerList("l1", "Food shop")).name).toBe("Food shop");
    expect(rename.mock.calls[0][0]).toBe(API_BASE_URL + "/api/records/lists/l1");
    expect(rename.mock.calls[0][1].method).toBe("PATCH");
    expect(JSON.parse(rename.mock.calls[0][1].body)).toEqual({ name: "Food shop" });

    const remove = mockFetch(204);
    await deleteTrackerList("l1");
    expect(remove.mock.calls[0][0]).toBe(API_BASE_URL + "/api/records/lists/l1");
    expect(remove.mock.calls[0][1].method).toBe("DELETE");
  });

  it("a conflict shows the server's reason and a missing list is not found", async () => {
    mockFetch(409, { detail: "You already have a list with that name." });
    await expect(createTrackerList("Groceries", "spending")).rejects.toThrow("You already have a list with that name.");

    mockFetch(404);
    await expect(deleteTrackerList("gone")).rejects.toBeInstanceOf(NotFoundError);
  });

  it("records and totals can be asked for one list", async () => {
    const records = mockFetch(200, { items: [{ ...{ id: "r1", amount: "60", unit: "", category: "milk", entry_date: "2026-12-05" }, list_id: "l1" }], total: 1, matched: 1 });

    const found = await getRecords({ listId: "l1", limit: 50 });

    expect(records.mock.calls[0][0]).toBe(API_BASE_URL + "/api/records?limit=50&list_id=l1");
    expect(found.items[0].listId).toBe("l1");

    const totals = mockFetch(200, { totals: [] });
    await getRecordTotals({ from: "2026-12-01", to: "2026-12-31", listId: "l1" });
    expect(totals.mock.calls[0][0]).toBe(API_BASE_URL + "/api/records/totals?from=2026-12-01&to=2026-12-31&list_id=l1");
  });

  it("saving sends the list only when there is one", async () => {
    const withList = mockFetch(200, { id: "r1", amount: "60", unit: "", category: "milk", entry_date: "2026-12-05", list_id: "l1" });
    await saveRecord("r1", { amount: "60", unit: "", category: "milk", entryDate: "2026-12-05", listId: "l1" });
    expect(JSON.parse(withList.mock.calls[0][1].body)).toEqual({
      amount: "60", unit: "", category: "milk", entry_date: "2026-12-05", list_id: "l1",
    });

    const without = mockFetch(200, { id: "r1", amount: "60", unit: "", category: "milk", entry_date: "2026-12-05" });
    await saveRecord("r1", { amount: "60", unit: "", category: "milk", entryDate: "2026-12-05" });
    expect(JSON.parse(without.mock.calls[0][1].body)).not.toHaveProperty("list_id");
  });

  it("a checklist list is created with the flag, and only when asked", async () => {
    const on = mockFetch(201, { ...SERVER, checklist: true });
    expect((await createTrackerList("Groceries", "spending", true)).checklist).toBe(true);
    expect(JSON.parse(on.mock.calls[0][1].body)).toEqual({ name: "Groceries", kind: "spending", checklist: true });

    const off = mockFetch(201, SERVER);
    await createTrackerList("Groceries", "spending");
    expect(JSON.parse(off.mock.calls[0][1].body)).toEqual({ name: "Groceries", kind: "spending" });
  });

  it("ticking a record sends done and returns the record with its done flag", async () => {
    const fetchMock = mockFetch(200, { id: "r1", amount: "60", unit: "", category: "milk", entry_date: "2026-12-05", list_id: "l1", done: true });

    const record = await setRecordDone("r1", true);

    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe(API_BASE_URL + "/api/records/r1/done");
    expect(init.method).toBe("PUT");
    expect(JSON.parse(init.body)).toEqual({ done: true });
    expect(record.done).toBe(true);
  });

  it("records come back with their done flag", async () => {
    mockFetch(200, { items: [{ id: "r1", amount: "60", unit: "", category: "milk", entry_date: "2026-12-05", done: true }], total: 1, matched: 1 });

    expect((await getRecords({})).items[0].done).toBe(true);
  });

  it("workout details come back as camelCase fields, and the empty ones are left out", async () => {
    mockFetch(200, {
      items: [
        { id: "r1", amount: "0", unit: "", category: "bench press", entry_date: "2026-12-05", sets: 3, reps: 10, weight: "40", weight_unit: "kg", minutes: 0 },
        { id: "r2", amount: "5", unit: "km", category: "ran", entry_date: "2026-12-06", sets: 0, reps: 0, weight: "", weight_unit: "", minutes: 28 },
      ],
      total: 2, matched: 2,
    });

    const { items } = await getRecords({});

    expect(items[0]).toEqual({ id: "r1", amount: "0", unit: "", category: "bench press", entryDate: "2026-12-05", sets: 3, reps: 10, weight: "40", weightUnit: "kg" });
    expect(items[1]).toEqual({ id: "r2", amount: "5", unit: "km", category: "ran", entryDate: "2026-12-06", minutes: 28 });
  });

  it("saving a workout sends its details, and only the ones given", async () => {
    const fetchMock = mockFetch(200, { id: "r1", amount: "0", unit: "", category: "bench press", entry_date: "2026-12-05" });

    await saveRecord("r1", {
      amount: "0", unit: "", category: "bench press", entryDate: "2026-12-05", listId: "w1", sets: 3, reps: 10, weight: "40", weightUnit: "kg",
    });

    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({
      amount: "0", unit: "", category: "bench press", entry_date: "2026-12-05", list_id: "w1",
      sets: 3, reps: 10, weight: "40", weight_unit: "kg",
    });
  });
});
