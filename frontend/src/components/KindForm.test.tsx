import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ExpenseRecord } from "../types";
import { KindForm } from "./KindForm";

const TODAY = "2026-12-21";

const show = (more: Partial<Parameters<typeof KindForm>[0]> = {}) => {
  const onSave = vi.fn();
  const onCancel = vi.fn();

  render(<KindForm kind="habit" editing={null} today={TODAY} saving={false} error="" suggestions={[]} onSave={onSave} onCancel={onCancel} {...more} />);

  return { onSave, onCancel };
};

afterEach(cleanup);

describe("the habit form", () => {
  it("saves a habit as done: an amount of 1 and no unit, on the day chosen", () => {
    const { onSave } = show();

    fireEvent.change(screen.getByLabelText("Habit"), { target: { value: "  Meditate " } });
    fireEvent.change(screen.getByLabelText("Day"), { target: { value: "2026-12-20" } });
    fireEvent.click(screen.getByRole("button", { name: "Add" }));

    expect(onSave).toHaveBeenCalledTimes(1);
    expect(onSave.mock.calls[0][1]).toEqual({ amount: "1", unit: "", category: "meditate", entryDate: "2026-12-20" });
  });

  it("will not save without a name, and says so", () => {
    const { onSave } = show();

    fireEvent.click(screen.getByRole("button", { name: "Add" }));

    expect(onSave).not.toHaveBeenCalled();
    expect(screen.getByRole("alert").textContent).toBe("Type the habit first.");
  });

  it("refuses a day in the future", () => {
    const { onSave } = show();

    fireEvent.change(screen.getByLabelText("Habit"), { target: { value: "read" } });
    fireEvent.change(screen.getByLabelText("Day"), { target: { value: "2026-12-30" } });
    fireEvent.click(screen.getByRole("button", { name: "Add" }));

    expect(onSave).not.toHaveBeenCalled();
    expect(screen.getByRole("alert").textContent).toBe("Choose a day that is not in the future.");
  });

  it("keeps the same record id when it is saved again after a failure", () => {
    const { onSave } = show();

    fireEvent.change(screen.getByLabelText("Habit"), { target: { value: "read" } });
    fireEvent.click(screen.getByRole("button", { name: "Add" }));
    fireEvent.click(screen.getByRole("button", { name: "Add" }));

    expect(onSave.mock.calls[0][0]).toBe(onSave.mock.calls[1][0]);
  });

  it("shows the server's reason", () => {
    show({ error: "That habit is already logged for that day." });

    expect(screen.getByRole("alert").textContent).toBe("That habit is already logged for that day.");
  });

  it("suggests the habits already used", () => {
    show({ suggestions: ["meditate", "read"] });

    expect(document.querySelectorAll("datalist option")).toHaveLength(2);
  });

  it("is disabled while saving", () => {
    show({ saving: true });

    expect((screen.getByRole("button", { name: "Saving…" }) as HTMLButtonElement).disabled).toBe(true);
  });
});

describe("the reading form", () => {
  it("saves a finished book as an amount of 1 with the unit book", () => {
    const { onSave } = show({ kind: "reading" });

    fireEvent.change(screen.getByLabelText("Title"), { target: { value: "Dune" } });
    fireEvent.click(screen.getByRole("button", { name: "Add" }));

    expect(onSave.mock.calls[0][1]).toEqual({ amount: "1", unit: "book", category: "dune", entryDate: TODAY });
  });

  it("keeps a title with a quote or a # as plain text", () => {
    const { onSave } = show({ kind: "reading" });

    fireEvent.change(screen.getByLabelText("Title"), { target: { value: '#"Hello" <b>x</b>' } });
    fireEvent.click(screen.getByRole("button", { name: "Add" }));

    expect(onSave.mock.calls[0][1].category).toBe('"hello" <b>x</b>');
  });

  it("will not take a title over 40 characters", () => {
    show({ kind: "reading" });

    expect((screen.getByLabelText("Title") as HTMLInputElement).maxLength).toBe(40);
  });
});

describe("changing a record", () => {
  const record: ExpenseRecord = { id: "abc", amount: "1", unit: "", category: "meditate", entryDate: "2026-12-10" };

  it("starts from the record and saves under its id, with Cancel", () => {
    const { onSave, onCancel } = show({ editing: record });

    expect((screen.getByLabelText("Habit") as HTMLInputElement).value).toBe("meditate");
    fireEvent.change(screen.getByLabelText("Day"), { target: { value: "2026-12-11" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    expect(onSave.mock.calls[0][0]).toBe("abc");
    expect(onSave.mock.calls[0][1].entryDate).toBe("2026-12-11");

    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(onCancel).toHaveBeenCalled();
  });
});
