import { afterEach, describe, expect, it, vi } from "vitest";
import {
  UnauthorizedError,
  deleteRecord,
  getRecordTotals,
  getRecordUnits,
  getRecords,
  saveRecord,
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

describe("Expense Tracker api", () => {
  it("lists records with the filters as query parameters and maps entry_date", async () => {
    const fetchMock = mockFetch(200, {
      items: [{ id: "r1", amount: "450", unit: "", category: "lunch", entry_date: "2026-12-05" }],
      total: 3, matched: 1,
    });

    const result = await getRecords({ from: "2026-12-01", to: "2026-12-31", category: "lunch", limit: 20 });

    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe(API_BASE_URL + "/api/records?from=2026-12-01&to=2026-12-31&category=lunch&limit=20");
    expect(init.credentials).toBe("include");
    expect(result).toEqual({
      items: [{ id: "r1", amount: "450", unit: "", category: "lunch", entryDate: "2026-12-05" }],
      total: 3, matched: 1,
    });
  });

  it("leaves empty filters out of the query", async () => {
    const fetchMock = mockFetch(200, { items: [], total: 0, matched: 0 });

    await getRecords({ category: "" });

    expect(fetchMock.mock.calls[0][0]).toBe(API_BASE_URL + "/api/records?");
  });

  it("saves under the given id with the server's field names", async () => {
    const fetchMock = mockFetch(200, { id: "r1", amount: "500", unit: "inr", category: "dinner", entry_date: "2026-12-04" });

    const saved = await saveRecord("r1", { amount: "500", unit: "inr", category: "dinner", entryDate: "2026-12-04" });

    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe(API_BASE_URL + "/api/records/r1");
    expect(init.method).toBe("PUT");
    expect(JSON.parse(init.body)).toEqual({ amount: "500", unit: "inr", category: "dinner", entry_date: "2026-12-04" });
    expect(saved).toEqual({ id: "r1", amount: "500", unit: "inr", category: "dinner", entryDate: "2026-12-04" });
  });

  it("deletes by id and accepts an empty answer", async () => {
    const fetchMock = mockFetch(204);

    await expect(deleteRecord("r1")).resolves.toBeUndefined();

    expect(fetchMock.mock.calls[0][0]).toBe(API_BASE_URL + "/api/records/r1");
    expect(fetchMock.mock.calls[0][1].method).toBe("DELETE");
  });

  it("returns the totals exactly as the server sent them", async () => {
    const fetchMock = mockFetch(200, { totals: [{ category: "lunch", unit: "", total: "750.5", count: 2 }] });

    const totals = await getRecordTotals({ from: "2026-12-01", to: "2026-12-31" });

    expect(fetchMock.mock.calls[0][0]).toBe(API_BASE_URL + "/api/records/totals?from=2026-12-01&to=2026-12-31");
    expect(totals).toEqual([{ category: "lunch", unit: "", total: "750.5", count: 2 }]);
  });

  it("lists the units used before", async () => {
    mockFetch(200, { units: ["km", "inr"] });

    await expect(getRecordUnits()).resolves.toEqual(["km", "inr"]);
  });

  it("signs the user out on a 401 and shows the server's reason on other errors", async () => {
    mockFetch(401);
    await expect(getRecords({})).rejects.toBeInstanceOf(UnauthorizedError);

    mockFetch(409, { detail: "You can keep at most 5000 records." });
    await expect(
      saveRecord("r1", { amount: "1", unit: "", category: "x", entryDate: "2026-12-05" }),
    ).rejects.toThrow("You can keep at most 5000 records.");
  });
});
