import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { FactProposal } from "../types";

const api = vi.hoisted(() => ({ resolveFactProposal: vi.fn() }));

vi.mock("../api", async (original) => ({ ...(await original<object>()), ...api }));

import { FactApproval } from "./FactApproval";

const proposal: FactProposal = {
  thread_id: "t1", conversation_id: "c1", user_message_id: "u1", assistant_message_id: "a1", created_at: "2026-12-28T10:00:00Z",
  items: [{ index: 0, kind: "reminder", op: "add", text: "Call the bank", previous: "", date: "2026-12-29", time: "17:00", repeat: "weekly" }],
};
const reminder = { saved: 1, problem: "" };

beforeEach(() => api.resolveFactProposal.mockReset().mockResolvedValue({ remembered: [], journaled: 0, recorded: 0, cards: [], reminder }));
afterEach(cleanup);

it("shows what will be set, and sends only what was changed", async () => {
  const onResolved = vi.fn();
  render(<FactApproval proposal={proposal} onResolved={onResolved} />);

  expect(screen.getByText(/every week/)).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Time"), { target: { value: "18:15" } });
  fireEvent.click(screen.getByRole("button", { name: "Set reminder" }));

  await waitFor(() => expect(onResolved).toHaveBeenCalledWith([], 0, 0, undefined, [], reminder));
  expect(api.resolveFactProposal).toHaveBeenCalledWith("t1", [{ index: 0, approve: true, time: "18:15" }]);
});

it("cannot be set without a time, and can be turned down", async () => {
  render(<FactApproval proposal={proposal} onResolved={vi.fn()} />);
  fireEvent.change(screen.getByLabelText("Time"), { target: { value: "" } });
  expect((screen.getByRole("button", { name: "Set reminder" }) as HTMLButtonElement).disabled).toBe(true);

  fireEvent.click(screen.getByRole("button", { name: "Not now" }));
  await waitFor(() => expect(api.resolveFactProposal).toHaveBeenCalledWith("t1", [{ index: 0, approve: false }]));
});
