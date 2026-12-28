import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import * as api from "../api";
import * as confirm from "../services/confirm";
import { localToday } from "../services/localDay";
import type { RecurringRule } from "../services/recurring";
import { RecurringCard } from "./RecurringCard";

vi.mock("../api", async (original) => ({
  ...(await original<typeof import("../api")>()), getRecurring: vi.fn(), saveRecurring: vi.fn(), deleteRecurring: vi.fn(),
}));

const rule = (change: Partial<RecurringRule> = {}): RecurringRule => ({
  id: "r1", list_id: "home", amount: "8000", unit: "rs", category: "rent", repeat: "monthly", start: "2026-01-31", end: null, zone: "Asia/Kathmandu",
  paused: false, next: "2027-01-31", stopped: "", ...change,
});
const onAdded = vi.fn();
const onLogout = vi.fn();
const open = () => render(<RecurringCard listId="home" units={["rs", "inr"]} onAdded={onAdded} onLogout={onLogout} />);
const type = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });

beforeEach(() => {
  onAdded.mockReset();
  onLogout.mockReset();
  vi.mocked(api.getRecurring).mockReset().mockResolvedValue([rule(), rule({ id: "r2", list_id: "other", category: "gym" })]);
  vi.mocked(api.saveRecurring).mockReset().mockImplementation(async (id, draft) => ({ ...draft, id, next: draft.start, stopped: "" }));
  vi.mocked(api.deleteRecurring).mockReset().mockResolvedValue();
});
afterEach(cleanup);

it("shows only what belongs to the open list, and when it comes next", async () => {
  open();
  expect(await screen.findByText("rent: 8000 rs")).toBeTruthy();
  expect(screen.getByText(/Every month\. Next: .*31 Jan/)).toBeTruthy();
  expect(screen.queryByText(/gym/)).toBeNull();
});

it("saves one in the unit used last, and reads the records again", async () => {
  open();
  await screen.findByText("rent: 8000 rs");
  type("What for", "Netflix");
  type("Amount each time", "500");
  fireEvent.click(screen.getByRole("button", { name: "Add recurring expense" }));

  expect(await screen.findByText("Saved. Today's is in your records.")).toBeTruthy();
  expect(vi.mocked(api.saveRecurring).mock.calls[0][1]).toMatchObject({ list_id: "home", amount: "500", unit: "rs", repeat: "monthly", start: localToday(), end: null, paused: false });
  expect(onAdded).toHaveBeenCalled();
});

it("sent again after a failure it keeps its id", async () => {
  vi.mocked(api.saveRecurring).mockRejectedValueOnce(new Error("HTTP 503"));
  open();
  await screen.findByText("rent: 8000 rs");
  type("What for", "Netflix");
  type("Amount each time", "500");
  const add = () => fireEvent.click(screen.getByRole("button", { name: "Add recurring expense" }));
  add();
  expect((await screen.findByRole("alert")).textContent).toBe("Could not save the recurring expense.");
  add();
  await screen.findByText(/^Saved\./);
  const [first, second] = vi.mocked(api.saveRecurring).mock.calls;
  expect(first[0]).toBe(second[0]);
});

it("says what is missing and sends nothing", async () => {
  open();
  await screen.findByText("rent: 8000 rs");
  const add = () => fireEvent.click(screen.getByRole("button", { name: "Add recurring expense" }));
  add();
  expect(screen.getByRole("alert").textContent).toContain("amount above 0");
  type("Amount each time", "5");
  add();
  expect(screen.getByRole("alert").textContent).toContain("what it is for");
  type("What for", "tea");
  type("Last day (optional)", "2020-01-01");
  add();
  expect(screen.getByRole("alert").textContent).toContain("before the first");
  expect(api.saveRecurring).not.toHaveBeenCalled();
});

it("pauses and resumes with everything else unchanged", async () => {
  open();
  fireEvent.click(await screen.findByRole("button", { name: "Pause: rent" }));
  await screen.findByText("Paused.");
  const { id, next, stopped, ...rest } = rule();
  expect(next && stopped === "").toBe(true);
  expect(api.saveRecurring).toHaveBeenCalledWith(id, { ...rest, paused: true });
});

it("says why it paused itself", async () => {
  vi.mocked(api.getRecurring).mockResolvedValue([rule({ paused: true, stopped: "full" })]);
  open();
  expect(await screen.findByText(/as many records as fit/)).toBeTruthy();
  expect(screen.getByRole("button", { name: "Resume: rent" })).toBeTruthy();
});

it("a change keeps its own time zone and first day; deleting asks first", async () => {
  const asked = vi.spyOn(confirm, "ask").mockResolvedValue(true);
  open();
  fireEvent.click(await screen.findByRole("button", { name: "Change: rent" }));
  type("Amount each time", "9000");
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  await waitFor(() => expect(api.saveRecurring).toHaveBeenCalledWith("r1", expect.objectContaining({ amount: "9000", zone: "Asia/Kathmandu", start: "2026-01-31" })));

  await screen.findByText(/counts from now on/);
  fireEvent.click(screen.getByRole("button", { name: "Delete: rent" }));
  await waitFor(() => expect(api.deleteRecurring).toHaveBeenCalledWith("r1"));
  expect(asked).toHaveBeenCalledOnce();
});
