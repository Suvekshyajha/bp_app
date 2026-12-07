import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ExpenseRecord } from "../types";
import { ExpenseForm } from "./ExpenseForm";

afterEach(cleanup);

const type = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });

function form(more: { editing?: ExpenseRecord | null; workout?: boolean } = {}) {
  const onSave = vi.fn();
  render(
    <ExpenseForm units={["km"]} editing={more.editing ?? null} today="2026-12-10" saving={false} error=""
      workout={more.workout ?? true} onSave={onSave} onCancel={vi.fn()} />,
  );
  return onSave;
}

const save = () => screen.getByRole("button", { name: /^Save/ }) as HTMLButtonElement;

describe("ExpenseForm in a workout list", () => {
  it("has the workout fields, and the amount is a distance that may stay empty", () => {
    form();

    for (const name of ["Sets", "Reps", "Weight", "Weight unit", "Minutes"]) expect(screen.getByLabelText(name)).toBeTruthy();
    expect(screen.getByLabelText("Distance (optional)")).toBeTruthy();
  });

  it("an ordinary list has none of them", () => {
    form({ workout: false });

    expect(screen.queryByLabelText("Sets")).toBeNull();
    expect(screen.getByLabelText("Amount")).toBeTruthy();
  });

  it("needs an exercise and at least one number", () => {
    form();

    expect(save().disabled).toBe(true);

    type("Category", "bench press");
    expect(save().disabled).toBe(true);

    type("Sets", "3");
    expect(save().disabled).toBe(false);
  });

  it("saves the details it was given, an amount of 0 and nothing else", () => {
    const onSave = form();

    type("Category", "Bench Press");
    type("Sets", "3");
    type("Reps", "10");
    type("Weight", "40");
    type("Weight unit", "kg");
    fireEvent.click(save());

    expect(onSave).toHaveBeenCalledTimes(1);
    expect(onSave.mock.calls[0][1]).toEqual({
      amount: "0", unit: "", category: "bench press", entryDate: "2026-12-10", sets: 3, reps: 10, weight: "40", weightUnit: "kg",
    });
  });

  it("a distance alone is enough, and keeps its unit", () => {
    const onSave = form();

    type("Category", "ran");
    type("Distance (optional)", "5.5");
    type("Unit", "km");
    fireEvent.click(save());

    expect(onSave.mock.calls[0][1]).toEqual({ amount: "5.5", unit: "km", category: "ran", entryDate: "2026-12-10" });
  });

  it("minutes alone is enough", () => {
    const onSave = form();

    type("Category", "plank");
    type("Minutes", "3");
    fireEvent.click(save());

    expect(onSave.mock.calls[0][1]).toMatchObject({ amount: "0", category: "plank", minutes: 3 });
  });

  it.each([
    ["Sets", "0"], ["Sets", "1000"], ["Sets", "2.5"], ["Reps", "-1"], ["Reps", "10001"], ["Minutes", "1441"], ["Minutes", "abc"],
    ["Weight", "abc"], ["Weight", "1.234"], ["Weight", "-5"],
  ])("refuses %s = %s", (label, value) => {
    form();
    type("Category", "bench press");
    type("Sets", "3");

    type(label, value);

    expect(save().disabled).toBe(true);
    expect(screen.getByText(/Sets, reps and minutes are whole numbers/)).toBeTruthy();
  });

  it("fills its fields when a workout is edited", () => {
    form({ editing: { id: "r1", amount: "0", unit: "", category: "bench press", entryDate: "2026-12-05", sets: 3, reps: 10, weight: "40", weightUnit: "kg", minutes: 25 } });

    expect((screen.getByLabelText("Sets") as HTMLInputElement).value).toBe("3");
    expect((screen.getByLabelText("Reps") as HTMLInputElement).value).toBe("10");
    expect((screen.getByLabelText("Weight") as HTMLInputElement).value).toBe("40");
    expect((screen.getByLabelText("Weight unit") as HTMLInputElement).value).toBe("kg");
    expect((screen.getByLabelText("Minutes") as HTMLInputElement).value).toBe("25");
    expect((screen.getByLabelText("Distance (optional)") as HTMLInputElement).value).toBe("");
  });

  it("clearing a detail while editing sends it as gone", () => {
    const onSave = form({ editing: { id: "r1", amount: "0", unit: "", category: "bench press", entryDate: "2026-12-05", sets: 3, minutes: 25 } });

    type("Sets", "");
    fireEvent.click(save());

    expect(onSave.mock.calls[0][1]).toEqual({ amount: "0", unit: "", category: "bench press", entryDate: "2026-12-05", minutes: 25 });
  });
});
