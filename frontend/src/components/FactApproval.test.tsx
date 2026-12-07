import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { FactProposal } from "../types";

const api = vi.hoisted(() => ({ resolveFactProposal: vi.fn() }));

vi.mock("../api", async (original) => ({ ...(await original<object>()), ...api }));

import { FactApproval } from "./FactApproval";

const proposal: FactProposal = {
  thread_id: "t1",
  conversation_id: "c1",
  user_message_id: "u1",
  assistant_message_id: "a1",
  created_at: "2026-11-30T10:00:00Z",
  items: [
    { index: 0, op: "add", text: "Is vegetarian", previous: "" },
    { index: 1, op: "replace", text: "Lives in Pokhara", previous: "Lives in Kathmandu" },
  ],
};

beforeEach(() => api.resolveFactProposal.mockReset());
afterEach(cleanup);

describe("FactApproval", () => {
  it("shows each proposed fact and what it replaces", () => {
    render(<FactApproval proposal={proposal} onResolved={vi.fn()} />);

    expect(screen.getByText("Is vegetarian")).toBeTruthy();
    expect(screen.getByText("Replaces: Lives in Kathmandu")).toBeTruthy();
  });

  it("sends only the kept facts, with the user's wording", async () => {
    api.resolveFactProposal.mockResolvedValue({ remembered: ["Vegetarian since 2020"], journaled: 0, recorded: 0 });
    const onResolved = vi.fn();
    render(<FactApproval proposal={proposal} onResolved={onResolved} />);

    fireEvent.click(screen.getAllByText("Edit")[0]);
    fireEvent.change(screen.getByLabelText("Edit fact"), { target: { value: "Vegetarian since 2020" } });
    fireEvent.keyDown(screen.getByLabelText("Edit fact"), { key: "Enter" });
    fireEvent.click(screen.getAllByRole("checkbox")[1]); // reject the second

    fireEvent.click(screen.getByText("Remember 1"));

    await waitFor(() => expect(onResolved).toHaveBeenCalledWith(["Vegetarian since 2020"], 0, 0));
    expect(api.resolveFactProposal).toHaveBeenCalledWith("t1", [
      { index: 0, approve: true, text: "Vegetarian since 2020" },
      { index: 1, approve: false },
    ]);
  });

  it("can reject everything", async () => {
    api.resolveFactProposal.mockResolvedValue({ remembered: [], journaled: 0, recorded: 0 });
    const onResolved = vi.fn();
    render(<FactApproval proposal={proposal} onResolved={onResolved} />);

    fireEvent.click(screen.getByText("Don't remember"));

    await waitFor(() => expect(onResolved).toHaveBeenCalledWith([], 0, 0));
    expect(api.resolveFactProposal).toHaveBeenCalledWith("t1", [
      { index: 0, approve: false },
      { index: 1, approve: false },
    ]);
  });
});
