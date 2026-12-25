import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { KindsCard } from "./KindsCard";

afterEach(cleanup);

it("shows a tile for each number, named after the habit, thing or list, and names empty lists in one line", () => {
  render(<KindsCard lists={[
    { listId: "h", name: "Habits", kind: "habit", tiles: [{ title: "meditate", value: "18 of 24 days", note: "longest run 6 days" }] },
    { listId: "wa", name: "Water", kind: "total", tiles: [{ title: "in total", value: "500 ml", note: "logged on 1 day" }] },
    { listId: "n", name: "Naps", kind: "average", tiles: [{ title: "on average", value: "1 hour", note: "a day, over 2 days logged" }] },
    { listId: "b", name: "Novels", kind: "reading", tiles: [{ title: "finished", value: "1 book", note: "Dune" }] },
    { listId: "things", name: "From your spending lists", kind: "spending", tiles: [{ title: "milk", value: "62 packets", note: "on 1 day" }] },
    { listId: "s", name: "Sleep", kind: "average", tiles: [] }, { listId: "r", name: "Books", kind: "reading", tiles: [] },
  ]} />);

  expect(within(screen.getByRole("list", { name: "Things you track" })).getAllByRole("listitem").map((item) => item.textContent?.trim())).toEqual([
    "Meditate18 of 24 daysLongest run 6 days", "Water500 mlIn total, logged on 1 day", "Naps1 hourOn average a day, over 2 days logged", "Novels1 bookFinished: Dune", "Milk62 packetsOn 1 day",
  ]);
  expect(screen.getByText("Nothing logged in Sleep, Books.")).toBeTruthy();
});
