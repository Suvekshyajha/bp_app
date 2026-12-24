import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { KindsCard } from "./KindsCard";

afterEach(cleanup);

it("shows each list with its numbers, and says when one has none", () => {
  render(<KindsCard lists={[
    { listId: "h", name: "Habits", tiles: [{ title: "meditate", value: "18 of 24 days", note: "longest run 6 days" }] },
    { listId: "s", name: "Sleep", tiles: [] },
  ]} />);

  expect(within(screen.getByRole("region", { name: "Habits" })).getByRole("listitem").textContent).toBe("Meditate18 of 24 dayslongest run 6 days");
  expect(within(screen.getByRole("region", { name: "Sleep" })).getByText("Nothing logged this month.")).toBeTruthy();
});
