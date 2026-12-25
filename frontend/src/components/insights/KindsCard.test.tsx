import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { KindsCard } from "./KindsCard";

afterEach(cleanup);

it("shows each list with its numbers, and names those with none in one line", () => {
  render(<KindsCard lists={[
    { listId: "h", name: "Habits", tiles: [{ title: "meditate", value: "18 of 24 days", note: "longest run 6 days" }] },
    { listId: "s", name: "Sleep", tiles: [] }, { listId: "r", name: "Books", tiles: [] },
  ]} />);

  expect(within(screen.getByRole("group", { name: "Habits" })).getByRole("listitem").textContent).toBe("Meditate18 of 24 dayslongest run 6 days");
  expect(screen.getByText("Nothing logged in Sleep, Books.")).toBeTruthy();
  expect(screen.queryByRole("group", { name: "Sleep" })).toBeNull();
});
