import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { FactProposal } from "../types";

const api = vi.hoisted(() => ({ resolveFactProposal: vi.fn() }));

vi.mock("../api", async (original) => ({ ...(await original<object>()), ...api }));

import { FactApproval } from "./FactApproval";

const journal = {
  index: 0, kind: "journal", op: "add", title: "Client proposal",
  text: "Finished the client proposal, felt good.", previous: "", date: "2026-12-03", date_unsure: false,
};
const fact = { index: 1, kind: "fact", op: "add", text: "Works as a consultant", previous: "" };

function proposal(...items: FactProposal["items"]): FactProposal {
  return {
    thread_id: "t1", conversation_id: "c1", user_message_id: "u1",
    assistant_message_id: "a1", created_at: "2026-12-04T10:00:00Z", items,
  };
}

beforeEach(() => api.resolveFactProposal.mockReset());
afterEach(cleanup);

describe("FactApproval with journal entries", () => {
  it("keeps journal entries and facts in separate, labelled groups", () => {
    render(<FactApproval proposal={proposal(journal, fact)} onResolved={vi.fn()} />);

    const entries = screen.getByRole("group", { name: "Save to your journal?" });
    const facts = screen.getByRole("group", { name: "Remember this about you?" });

    expect(within(entries).getByDisplayValue("Client proposal")).toBeTruthy();
    expect(within(entries).queryByText("Works as a consultant")).toBeNull();
    expect(within(facts).getByText("Works as a consultant")).toBeTruthy();
    expect((within(entries).getByLabelText("Entry date") as HTMLInputElement).value).toBe("2026-12-03");
  });

  it("asks the user to check a date the message did not make clear", () => {
    render(<FactApproval proposal={proposal({ ...journal, date_unsure: true })} onResolved={vi.fn()} />);

    expect(screen.getByText(/check the date/i)).toBeTruthy();
  });

  it("sends the edited title, text and date with the entry", async () => {
    api.resolveFactProposal.mockResolvedValue({ remembered: [], journaled: 1, recorded: 0 });
    const onResolved = vi.fn();
    render(<FactApproval proposal={proposal(journal)} onResolved={onResolved} />);

    fireEvent.change(screen.getByLabelText("Entry title"), { target: { value: "Big day" } });
    fireEvent.change(screen.getByLabelText("Entry text"), { target: { value: "Sent it." } });
    fireEvent.change(screen.getByLabelText("Entry date"), { target: { value: "2026-12-02" } });
    fireEvent.click(screen.getByRole("button", { name: "Save to journal" }));

    await waitFor(() => expect(onResolved).toHaveBeenCalledWith([], 1, 0));
    expect(api.resolveFactProposal).toHaveBeenCalledWith("t1", [
      { index: 0, approve: true, title: "Big day", text: "Sent it.", date: "2026-12-02" },
    ]);
  });

  it("can keep the fact and leave out the entry", async () => {
    api.resolveFactProposal.mockResolvedValue({ remembered: ["Works as a consultant"], journaled: 0, recorded: 0 });
    render(<FactApproval proposal={proposal(journal, fact)} onResolved={vi.fn()} />);

    fireEvent.click(screen.getByRole("checkbox", { name: "Save this entry" }));
    fireEvent.click(screen.getByRole("button", { name: "Save 1" }));

    await waitFor(() => expect(api.resolveFactProposal).toHaveBeenCalled());
    expect(api.resolveFactProposal.mock.calls[0][1]).toEqual([
      { index: 0, approve: false },
      { index: 1, approve: true },
    ]);
  });

  it("does not offer a future date", () => {
    render(<FactApproval proposal={proposal(journal)} onResolved={vi.fn()} />);

    expect((screen.getByLabelText("Entry date") as HTMLInputElement).max).toMatch(/^\d{4}-\d{2}-\d{2}$/);
  });
});
