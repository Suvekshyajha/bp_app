import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import * as api from "../../api";
import { StudyPage } from "../../pages/StudyPage";
import type { StudyCard } from "../../types";

vi.mock("../../api", async (original) => ({
  ...(await original<typeof import("../../api")>()),
  getDueCards: vi.fn(), getDocuments: vi.fn(), getStudyTopics: vi.fn(), reviewCard: vi.fn(),
}));
vi.mock("../../services/localDay", () => ({ localToday: () => "2026-12-24" }));

const card = (id: string, topic: string): StudyCard => ({
  id, documentId: "d", sourceName: "Notes.pdf", chunkIndex: 0, page: 1, topic, origin: "notes", passage: "P", question: id + "?", answer: "A", dueOn: "2026-12-24", reps: 0,
});
const ALL = [card("cell-1", "Cells"), card("rock-1", "Rocks"), card("cell-2", "Cells")];

beforeEach(() => {
  let left = ALL;
  vi.mocked(api.getDocuments).mockResolvedValue([]);
  vi.mocked(api.reviewCard).mockImplementation(async (id) => {
    left = left.filter((one) => one.id !== id);
    return ALL[0];
  });
  vi.mocked(api.getDueCards).mockImplementation(async (_today, _limit, topic) => ({
    cards: left.filter((one) => topic === undefined || one.topic === topic), counts: { total: 3, due: left.length, new: 3, reviewedToday: 0 },
  }));
  vi.mocked(api.getStudyTopics).mockResolvedValue([
    { topic: "Cells", cards: 4, due: 2, known: 1, lapses: 3 }, { topic: "", cards: 1, due: 0, known: 1, lapses: 0 },
  ]);
  render(<MemoryRouter><StudyPage displayName="Asha" onLogout={vi.fn()} /></MemoryRouter>);
});
afterEach(() => {
  cleanup();
  vi.resetAllMocks();
});

const tab = (name: RegExp) => fireEvent.click(screen.getByRole("tab", { name }));
const press = (name: string | RegExp) => fireEvent.click(screen.getByRole("button", { name }));

it("shows how far each topic is, with a review only where something is due", async () => {
  tab(/Topics/);
  const cells = (await screen.findByRole("heading", { name: "Cells" })).closest("li");
  const none = screen.getByRole("heading", { name: "Cards without a topic" }).closest("li");

  expect(cells?.textContent).toBe("Cells1 of 4 known2 cards dueForgotten 3 timesReview");
  expect(none?.textContent).toBe("Cards without a topic1 of 1 knownNothing due");
});

it("reviews one topic to its end, then all of them again", async () => {
  tab(/Topics/);
  fireEvent.click(await screen.findByRole("button", { name: "Review Cells" }));

  expect(await screen.findByText("cell-1?")).toBeTruthy();
  expect(document.querySelector(".flash-progress")?.textContent).toBe("1 / 2");
  for (const next of ["cell-2?", "This topic is done for today"]) {
    fireEvent.keyDown(document.body, { key: " " });
    fireEvent.keyDown(document.body, { key: "2" });
    expect(await screen.findByText(next)).toBeTruthy();
  }
  press("Review all topics");
  expect(await screen.findByText("rock-1?")).toBeTruthy();
  await waitFor(() => expect(screen.queryByText(/^Only:/)).toBeNull());
});
