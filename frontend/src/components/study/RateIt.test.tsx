import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import * as api from "../../api";
import { RateIt } from "./RateIt";

vi.mock("../../api", async (original) => ({ ...(await original<typeof import("../../api")>()), rateStudy: vi.fn() }));

afterEach(() => {
  cleanup();
  vi.resetAllMocks();
});

const press = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
const pressed = (name: string) => screen.getByRole("button", { name }).getAttribute("aria-pressed");

it("saves a thumb down, then its reason, and has no box to write in", async () => {
  vi.mocked(api.rateStudy).mockResolvedValue();
  render(<RateIt kind="card" id="c1" />);

  press("Thumbs down");
  await screen.findByText(/Pick a reason/);
  press("Incomplete");
  await screen.findByText(/written with this in mind/);

  expect(vi.mocked(api.rateStudy).mock.calls.map(([sent]) => sent)).toEqual([
    { kind: "card", id: "c1", rating: "down", reason: "" },
    { kind: "card", id: "c1", rating: "down", reason: "incomplete" },
  ]);
  expect(screen.queryByRole("textbox")).toBeNull();
});

it("takes the rating back when the same thumb is pressed again", async () => {
  vi.mocked(api.rateStudy).mockResolvedValue();
  render(<RateIt kind="answer" id="a1" />);

  press("Thumbs up");
  await screen.findByText("Thanks.");
  press("Thumbs up");

  await waitFor(() => expect(api.rateStudy).toHaveBeenLastCalledWith({ kind: "answer", id: "a1", rating: "", reason: "" }));
  expect(pressed("Thumbs up")).toBe("false");
});

it("shows what is really saved when saving fails", async () => {
  vi.mocked(api.rateStudy).mockRejectedValue(new Error("down"));
  render(<RateIt kind="answer" id="a1" />);

  press("Thumbs down");

  expect(await screen.findByText(/could not be saved/)).toBeTruthy();
  expect(pressed("Thumbs down")).toBe("false");
  expect(screen.queryByRole("group", { name: "What was wrong?" })).toBeNull();
});
