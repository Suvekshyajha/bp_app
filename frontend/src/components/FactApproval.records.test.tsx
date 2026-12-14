import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { FactProposal } from "../types";

const api = vi.hoisted(() => ({ resolveFactProposal: vi.fn() }));

vi.mock("../api", async (original) => ({ ...(await original<object>()), ...api }));

import { FactApproval } from "./FactApproval";

const lunch = {
  index: 0, kind: "record", op: "add", text: "", previous: "",
  amount: "450", unit: "", category: "lunch", date: "2026-12-10", date_assumed: true,
};
const run = {
  index: 1, kind: "record", op: "add", text: "", previous: "",
  amount: "5", unit: "km", category: "ran", date: "2026-12-09", date_assumed: false,
};
const bench = {
  index: 0, kind: "record", op: "add", text: "", previous: "",
  amount: "0", unit: "", category: "bench press", date: "2026-12-10", date_assumed: true,
  list_id: "w1", list_name: "Gym", sets: 3, reps: 10, weight: "40", weight_unit: "kg", minutes: 0,
  detail_text: "3 x 10 at 40 kg",
};
const box = (label: string) => screen.getByLabelText(label) as HTMLInputElement;
const journal = {
  index: 2, kind: "journal", op: "add", title: "Day", text: "A good day.", previous: "", date: "2026-12-03", date_unsure: false,
};
const fact = { index: 3, kind: "fact", op: "add", text: "Works as a consultant", previous: "" };

function proposal(...items: FactProposal["items"]): FactProposal {
  return {
    thread_id: "t1", conversation_id: "c1", user_message_id: "u1",
    assistant_message_id: "a1", created_at: "2026-12-10T10:00:00Z", items,
  };
}

const amount = (position = 0) => screen.getAllByLabelText("Amount")[position] as HTMLInputElement;
const category = (position = 0) => screen.getAllByLabelText("Category")[position] as HTMLInputElement;
const unit = (position = 0) => screen.getAllByLabelText("Unit")[position] as HTMLInputElement;
const day = (position = 0) => screen.getAllByLabelText("Date")[position] as HTMLInputElement;
const save = (name: RegExp) => screen.getByRole("button", { name }) as HTMLButtonElement;
const type = (input: HTMLInputElement, value: string) => fireEvent.change(input, { target: { value } });

beforeEach(() => {
  api.resolveFactProposal.mockReset();
  api.resolveFactProposal.mockResolvedValue({ remembered: [], journaled: 0, recorded: 1 });
});
afterEach(cleanup);

describe("FactApproval with number records", () => {
  it("shows exactly what will be saved, with an empty unit shown as such", () => {
    render(<FactApproval proposal={proposal(lunch)} onResolved={vi.fn()} />);

    const group = screen.getByRole("group", { name: "Save these records?" });

    expect(within(group).getByDisplayValue("450")).toBeTruthy();
    expect(category().value).toBe("lunch");
    expect(unit().value).toBe("");
    expect(unit().placeholder).toBe("no unit");
    expect(day().value).toBe("2026-12-10");
  });

  it("labels a day the user did not say, until they pick one", () => {
    render(<FactApproval proposal={proposal(lunch)} onResolved={vi.fn()} />);

    expect(screen.getByText("Today (you didn't say a day)")).toBeTruthy();

    type(day(), "2026-12-08");

    expect(screen.queryByText("Today (you didn't say a day)")).toBeNull();
  });

  it("shows the old values of a correction", () => {
    const update = { ...lunch, op: "update", amount: "350", previous: "450 lunch on 2026-12-09", date: "2026-12-09", date_assumed: false };
    render(<FactApproval proposal={proposal(update)} onResolved={vi.fn()} />);

    expect(screen.getByText("Was: 450 lunch on 2026-12-09")).toBeTruthy();
    expect(amount().value).toBe("350");
  });

  it("needs a positive amount and a category before it can be saved", () => {
    render(<FactApproval proposal={proposal(lunch)} onResolved={vi.fn()} />);
    expect(save(/Save record/).disabled).toBe(false);

    for (const bad of ["", "0", "-5", "1.234", "abc"]) {
      type(amount(), bad);
      expect(save(/Save record/).disabled).toBe(true);
    }

    type(amount(), "450");
    type(category(), "   ");
    expect(save(/Save record/).disabled).toBe(true);
    type(category(), "food");
    expect(save(/Save record/).disabled).toBe(false);
  });

  it("sends nothing but approval when nothing was edited", async () => {
    const onResolved = vi.fn();
    render(<FactApproval proposal={proposal(lunch)} onResolved={onResolved} />);

    fireEvent.click(save(/Save record/));

    await waitFor(() => expect(onResolved).toHaveBeenCalledWith([], 0, 1));
    expect(api.resolveFactProposal).toHaveBeenCalledWith("t1", [{ index: 0, approve: true }]);
  });

  it("sends only the fields that were edited", async () => {
    render(<FactApproval proposal={proposal(lunch)} onResolved={vi.fn()} />);

    type(category(), "Dinner");
    type(unit(), "inr");
    type(amount(), "1,250.5");
    type(day(), "2026-12-05");
    fireEvent.click(save(/Save record/));

    await waitFor(() => expect(api.resolveFactProposal).toHaveBeenCalled());
    expect(api.resolveFactProposal).toHaveBeenCalledWith("t1", [
      { index: 0, approve: true, amount: "1250.5", unit: "inr", category: "dinner", date: "2026-12-05" },
    ]);
  });

  it("sends the no-unit marker when a proposed unit is cleared", async () => {
    render(<FactApproval proposal={proposal(run)} onResolved={vi.fn()} />);

    type(unit(), "");
    fireEvent.click(save(/Save record/));

    await waitFor(() => expect(api.resolveFactProposal).toHaveBeenCalled());
    expect(api.resolveFactProposal).toHaveBeenCalledWith("t1", [{ index: 1, approve: true, unit: "-" }]);
  });

  it("leaves out an item that is unchecked and counts the rest", async () => {
    render(<FactApproval proposal={proposal(lunch, run)} onResolved={vi.fn()} />);
    expect(save(/Save 2 records/)).toBeTruthy();

    fireEvent.click(screen.getAllByLabelText("Save this record")[0]);
    expect(save(/Save record/)).toBeTruthy();

    fireEvent.click(save(/Save record/));

    await waitFor(() => expect(api.resolveFactProposal).toHaveBeenCalled());
    expect(api.resolveFactProposal).toHaveBeenCalledWith("t1", [
      { index: 0, approve: false }, { index: 1, approve: true },
    ]);
  });

  it("'Not now' rejects every record", async () => {
    render(<FactApproval proposal={proposal(lunch)} onResolved={vi.fn()} />);

    fireEvent.click(screen.getByRole("button", { name: "Not now" }));

    await waitFor(() => expect(api.resolveFactProposal).toHaveBeenCalledWith("t1", [{ index: 0, approve: false }]));
  });

  it("shows records, journal entries and facts in their own groups", () => {
    render(<FactApproval proposal={proposal(lunch, journal, fact)} onResolved={vi.fn()} />);

    expect(screen.getByRole("group", { name: "Save these records?" })).toBeTruthy();
    expect(screen.getByRole("group", { name: "Save to your journal?" })).toBeTruthy();
    expect(screen.getByRole("group", { name: "Remember this about you?" })).toBeTruthy();
    expect(save(/^Save$/)).toBeTruthy();
  });

  it("shows a problem and lets the user try again", async () => {
    api.resolveFactProposal.mockRejectedValueOnce(new Error("HTTP 500"));
    render(<FactApproval proposal={proposal(lunch)} onResolved={vi.fn()} />);

    fireEvent.click(save(/Save record/));

    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(save(/Save record/).disabled).toBe(false);
  });

  it("shows the list a record will be saved into", () => {
    render(<FactApproval proposal={proposal({ ...lunch, list_id: "g1", list_name: "Groceries" })} onResolved={vi.fn()} />);

    expect(screen.getByText("Saving to Groceries")).toBeTruthy();
  });

  it("a record with no list name shows no list line", () => {
    render(<FactApproval proposal={proposal(lunch)} onResolved={vi.fn()} />);

    expect(screen.queryByText(/^Saving to /)).toBeNull();
  });

  it("a workout shows its details and an empty amount instead of 0", () => {
    render(<FactApproval proposal={proposal(bench)} onResolved={vi.fn()} />);

    expect(box("Sets").value).toBe("3");
    expect(box("Reps").value).toBe("10");
    expect(box("Weight").value).toBe("40");
    expect(screen.getByText("Saving to Gym")).toBeTruthy();
    expect(amount().value).toBe("");
    expect(category().value).toBe("bench press");
    expect(save(/^Save/).disabled).toBe(false);
  });

  it("a workout can be saved with no amount, and sends nothing but approval", async () => {
    render(<FactApproval proposal={proposal(bench)} onResolved={vi.fn()} />);

    fireEvent.click(save(/^Save/));

    await waitFor(() => expect(api.resolveFactProposal).toHaveBeenCalled());
    expect(api.resolveFactProposal.mock.calls[0][1]).toEqual([{ index: 0, approve: true }]);
  });

  it("a workout still refuses an amount that is not a number", () => {
    render(<FactApproval proposal={proposal(bench)} onResolved={vi.fn()} />);

    type(amount(), "abc");

    expect(save(/^Save/).disabled).toBe(true);
  });

  it("a workout with a distance keeps it", async () => {
    render(<FactApproval proposal={proposal({ ...bench, amount: "5", unit: "km", detail_text: "28 min", minutes: 28 })} onResolved={vi.fn()} />);

    expect(amount().value).toBe("5");
    expect(box("Minutes").value).toBe("28");
  });

  it("sends the workout values the user changed, and a cleared one as a dash", async () => {
    render(<FactApproval proposal={proposal(bench)} onResolved={vi.fn()} />);

    type(box("Sets"), "4");
    type(box("Weight"), "");
    fireEvent.click(save(/^Save/));

    await waitFor(() => expect(api.resolveFactProposal).toHaveBeenCalled());
    expect(api.resolveFactProposal.mock.calls[0][1]).toEqual([{ index: 0, approve: true, sets: "4", weight: "-" }]);
  });

  it("refuses reps that are not a whole number", () => {
    render(<FactApproval proposal={proposal(bench)} onResolved={vi.fn()} />);

    type(box("Reps"), "ten");

    expect(save(/^Save/).disabled).toBe(true);
  });

  it("an ordinary record has no workout boxes", () => {
    render(<FactApproval proposal={proposal(lunch)} onResolved={vi.fn()} />);

    expect(screen.queryByLabelText("Sets")).toBeNull();
  });

  it("an ordinary record still needs an amount", () => {
    render(<FactApproval proposal={proposal(lunch)} onResolved={vi.fn()} />);

    type(amount(), "");

    expect(save(/^Save/).disabled).toBe(true);
  });
});

describe("FactApproval with budget cards", () => {
  const budget = { list_id: "g1", list_name: "Groceries", sentence: "Groceries: 4,550 left of 5,000." };

  it("hands the budget cards of an approved save to the chat", async () => {
    api.resolveFactProposal.mockResolvedValue({ remembered: [], journaled: 0, recorded: 1, cards: [budget] });
    const onResolved = vi.fn();
    render(<FactApproval proposal={proposal(lunch)} onResolved={onResolved} />);

    fireEvent.click(save(/Save record/));

    await waitFor(() => expect(onResolved).toHaveBeenCalledWith([], 0, 1, undefined, [budget]));
  });

  it("calls as before when there are no cards", async () => {
    api.resolveFactProposal.mockResolvedValue({ remembered: [], journaled: 0, recorded: 1, cards: [] });
    const onResolved = vi.fn();
    render(<FactApproval proposal={proposal(lunch)} onResolved={onResolved} />);

    fireEvent.click(save(/Save record/));

    await waitFor(() => expect(onResolved).toHaveBeenCalledWith([], 0, 1));
  });
});
