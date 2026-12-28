import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import * as api from "../api";
import * as confirm from "../services/confirm";
import { remindersChanged, type Reminder } from "../services/reminders";
import { ReminderBell } from "./ReminderBell";
import { RemindersCard } from "./RemindersCard";

vi.mock("../api", async (original) => ({
  ...(await original<typeof import("../api")>()), getReminders: vi.fn(), saveReminder: vi.fn(), deleteReminder: vi.fn(), seeReminder: vi.fn(),
}));

const DUE = "2026-12-28T09:00:00Z";
const one = (change: Partial<Reminder> = {}): Reminder => ({
  id: "a", text: "Call the bank", day: "2026-12-28", time: "09:00", zone: "UTC", repeat: "none", email: false, next_at: null, due_at: DUE, late: false, seen: false, ...change,
});
let all: Reminder[];
let mail: boolean;
const onLogout = vi.fn();
const said = () => document.querySelector(".reminder-now")!.textContent;
// In steps: what an answer sets off is only there after the page has drawn it
const pass = async (minutes: number) => {
  for (let at = 0; at <= minutes; at += 1) await act(() => vi.advanceTimersByTimeAsync(at === 0 ? 0 : 60_000));
};
const bell = () => render(<MemoryRouter><ReminderBell onLogout={onLogout} /></MemoryRouter>);
const card = () => render(<MemoryRouter><RemindersCard onLogout={onLogout} /></MemoryRouter>);

beforeEach(() => {
  all = [one()];
  mail = false;
  onLogout.mockReset();
  vi.mocked(api.getReminders).mockReset().mockImplementation(async () => ({ reminders: [...all], email_available: mail }));
  vi.mocked(api.saveReminder).mockReset().mockImplementation(async (id, draft) => one({ ...draft, id, next_at: "2027-01-04T09:00:00Z", due_at: null, seen: true }));
  vi.mocked(api.deleteReminder).mockReset().mockResolvedValue();
  vi.mocked(api.seeReminder).mockReset().mockResolvedValue();
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

it("counts what is due, and Done names the time that was seen", async () => {
  bell();
  await screen.findByLabelText("Reminders, 1 due");
  all = [one({ seen: true })];
  fireEvent.click(screen.getByRole("button", { name: "Done: Call the bank", hidden: true }));

  await screen.findByLabelText("Reminders");
  expect(api.seeReminder).toHaveBeenCalledWith("a", DUE);
});

it("announces one that goes off now, but not what was waiting already", async () => {
  bell();
  await screen.findByLabelText("Reminders, 1 due");
  expect(said()).toBe("");

  all = [one(), one({ id: "b", text: "Water the plants" })];
  act(remindersChanged);
  await waitFor(() => expect(said()).toContain("Water the plants"));
  expect(said()).not.toContain("bank");
});

it("does not keep asking while nothing is due, so a forgotten tab is still logged out", async () => {
  vi.useFakeTimers();
  all = [one({ seen: true })];
  bell();
  await pass(60);

  expect(api.getReminders).toHaveBeenCalledTimes(1);
});

it("gives up when the server does not come round", async () => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date("2026-12-28T08:59:00Z"));
  all = [one({ next_at: DUE, due_at: null, seen: true })];
  bell();
  await pass(60);

  expect(api.getReminders).toHaveBeenCalledTimes(4); // the first, and three looks
});

it("a login that ended logs out", async () => {
  vi.mocked(api.getReminders).mockRejectedValue(new api.UnauthorizedError());
  bell();
  await waitFor(() => expect(onLogout).toHaveBeenCalled());
});

const fill = (text: string, time: string) => {
  fireEvent.change(screen.getByLabelText("Remind me to"), { target: { value: text } });
  fireEvent.change(screen.getByLabelText("Time"), { target: { value: time } });
  fireEvent.click(screen.getByRole("button", { name: "Add reminder" }));
};

it("saves a new reminder in the zone of this device; sent twice it keeps its id", async () => {
  vi.mocked(api.saveReminder).mockRejectedValueOnce(new Error("That time has already passed."));
  card();
  await screen.findByText("Call the bank");
  fill("Pay the rent", "10:30");
  expect((await screen.findByRole("alert")).textContent).toBe("That time has already passed.");
  fireEvent.click(screen.getByRole("button", { name: "Add reminder" }));
  await screen.findByText(/^Saved\. Next:/);

  const [first, second] = vi.mocked(api.saveReminder).mock.calls;
  expect(first[0]).toBe(second[0]);
  expect(second[1]).toMatchObject({ text: "Pay the rent", time: "10:30", repeat: "none", email: false, zone: Intl.DateTimeFormat().resolvedOptions().timeZone });
});

it("asks for what is missing and sends nothing", async () => {
  card();
  await screen.findByText("Call the bank");
  fill("", "10:30");
  expect(screen.getByRole("alert").textContent).toContain("Write what");
  fill("Pay", "");
  expect(screen.getByRole("alert").textContent).toContain("day and a time");
  expect(api.saveReminder).not.toHaveBeenCalled();
});

it("offers email only when the server can send it", async () => {
  card();
  await screen.findByText("Call the bank");
  expect(screen.queryByLabelText(/email/)).toBeNull();
  mail = true;
  act(remindersChanged);
  expect(await screen.findByLabelText(/email/)).toBeTruthy();
});

it("a change keeps the reminder's own time zone, and says so", async () => {
  all = [one({ zone: "Pacific/Chatham", next_at: "2027-01-04T09:00:00Z", repeat: "monthly", day: "2026-12-31" })];
  card();
  fireEvent.click(await screen.findByRole("button", { name: "Change: Call the bank" }));
  expect(screen.getByText("The time is that of Pacific/Chatham.")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

  await waitFor(() => expect(api.saveReminder).toHaveBeenCalledWith("a", expect.objectContaining({ zone: "Pacific/Chatham", day: "2026-12-31" })));
});

it("asks before it deletes", async () => {
  const asked = vi.spyOn(confirm, "ask").mockResolvedValueOnce(false).mockResolvedValueOnce(true);
  card();
  const button = await screen.findByRole("button", { name: "Delete: Call the bank" });
  fireEvent.click(button);
  await waitFor(() => expect(asked).toHaveBeenCalledTimes(1));
  expect(api.deleteReminder).not.toHaveBeenCalled();
  fireEvent.click(button);
  await waitFor(() => expect(api.deleteReminder).toHaveBeenCalledWith("a"));
});

it("says when they could not be loaded, and tries again", async () => {
  vi.mocked(api.getReminders).mockRejectedValueOnce(new Error("HTTP 503"));
  card();
  const problem = await screen.findByText(/could not be loaded/);
  fireEvent.click(within(problem).getByRole("button", { name: "Load reminders again" }));
  await screen.findByText("Call the bank");
});
