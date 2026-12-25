import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { shortDay } from "../../services/insightsPeriod";
import type { ExpenseRecord, JournalDay } from "../../types";
import { ActivityCard } from "./ActivityCard";

const rec = (id: string, entryDate: string, listId: string): ExpenseRecord => ({ id, amount: "5", unit: "km", category: "run", entryDate, listId });
const RECORDS = [rec("a", "2026-12-05", "w1"), rec("b", "2026-12-09", "s1"), rec("c", "2026-12-06", "w1")];
const DAYS: JournalDay[] = [{ date: "2026-12-05", count: 1, mood: null }, { date: "2026-12-12", count: 2, mood: 4 }, { date: "2026-12-13", count: 1, mood: null }];
// The page is read in the reader's own date format ("5 December" or "December 5")
const spoken = (day: number) => new Date(2026, 11, day).toLocaleDateString(undefined, { day: "numeric", month: "long" });
const show = (workoutIds: Set<string> | null, days: JournalDay[] | null) =>
  render(<ActivityCard records={RECORDS} workoutIds={workoutIds} days={days} month={{ year: 2026, month: 11 }} today="2026-12-24" />);

afterEach(cleanup);

describe("the calendar of training and writing", () => {
  it("has one cell per day, each labelled with what happened that day", () => {
    show(new Set(["w1"]), DAYS);

    expect(screen.getAllByRole("listitem")).toHaveLength(31);
    expect(screen.getByLabelText(`${spoken(5)}: trained, wrote`)).toBeTruthy();
    expect(screen.getByLabelText(`${spoken(12)}: wrote`)).toBeTruthy();
    expect(screen.getByLabelText(`${spoken(9)}: nothing recorded`)).toBeTruthy(); // a spending record is not training
    expect(screen.getByLabelText(`${spoken(25)}: still to come`)).toBeTruthy();
  });

  it("names the dates instead while there are only one or two", () => {
    show(new Set(["w1"]), null);

    expect(screen.queryByRole("list")).toBeNull();
    expect(screen.getByText(`On ${shortDay("2026-12-05")} and ${shortDay("2026-12-06")}.`)).toBeTruthy();
  });

  it("explains only the marks it uses", () => {
    show(null, DAYS);

    expect(screen.queryByText("Trained")).toBeNull();
    expect(screen.getByText("Wrote")).toBeTruthy();
  });
});
