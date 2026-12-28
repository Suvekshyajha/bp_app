import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { useStudySession } from "./useStudySession";
import { getDueCards, reviewCard } from "../api";
import type { StudyCard } from "../types";

vi.mock("../api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../api")>()),
  getDueCards: vi.fn(),
  reviewCard: vi.fn(),
}));

vi.mock("../services/localDay", () => ({ localToday: () => "2026-12-24" }));

const dueMock = vi.mocked(getDueCards);
const reviewMock = vi.mocked(reviewCard);

function card(id: string): StudyCard {
  return {
    id, documentId: "d1", sourceName: "Notes.pdf", chunkIndex: 0, page: 3,
    passage: "Passage " + id, question: "Question " + id + "?", answer: "Answer " + id, topic: "", origin: "notes", dueOn: "2026-12-24", reps: 0,
  };
}

const COUNTS = { total: 2, due: 2, new: 2, reviewedToday: 0 };

afterEach(() => vi.resetAllMocks());

describe("useStudySession", () => {
  it("loads the due cards for the device's day and shows the first with its answer hidden", async () => {
    dueMock.mockResolvedValue({ cards: [card("a"), card("b")], counts: COUNTS });

    const { result } = renderHook(() => useStudySession());
    await waitFor(() => expect(result.current.loading).toBe(false));

    expect(dueMock).toHaveBeenCalledWith("2026-12-24", expect.any(Number));
    expect(result.current.current?.id).toBe("a");
    expect(result.current.remaining).toBe(2);
    expect(result.current.revealed).toBe(false);
  });

  it("reveals the answer, then a grade is sent and the next card shows hidden again", async () => {
    dueMock.mockResolvedValue({ cards: [card("a"), card("b")], counts: COUNTS });
    reviewMock.mockResolvedValue(card("a"));
    const { result } = renderHook(() => useStudySession());
    await waitFor(() => expect(result.current.loading).toBe(false));

    act(() => result.current.reveal());
    expect(result.current.revealed).toBe(true);

    await act(async () => {
      await result.current.grade("good");
    });

    expect(reviewMock).toHaveBeenCalledWith("a", "good", "2026-12-24");
    expect(result.current.current?.id).toBe("b");
    expect(result.current.revealed).toBe(false);
    expect(result.current.remaining).toBe(1);
  });

  it("does not show a failed grade on the topic that was chosen meanwhile", async () => {
    dueMock.mockImplementation(async (_day, _limit, topic) => ({ cards: [card(topic ?? "all")], counts: COUNTS }));
    let refuse: (reason: Error) => void = () => {};
    reviewMock.mockReturnValue(new Promise((_, reject) => (refuse = reject)));
    const { result } = renderHook(() => useStudySession());
    await waitFor(() => expect(result.current.current?.id).toBe("all"));
    act(() => result.current.reveal());
    act(() => void result.current.grade("good"));
    await act(async () => result.current.choose({ name: "B", due: 1 }));
    await act(async () => refuse(new Error("The grade failed.")));

    expect([result.current.current?.id, result.current.error]).toEqual(["B", ""]);
  });

  it("does not bring a graded card back with an answer from before the grade", async () => {
    dueMock.mockResolvedValueOnce({ cards: [card("a"), card("b")], counts: COUNTS });
    reviewMock.mockResolvedValue(card("a"));
    const { result } = renderHook(() => useStudySession());
    await waitFor(() => expect(result.current.current?.id).toBe("a"));
    act(() => result.current.reveal());
    let old: (found: { cards: StudyCard[]; counts: typeof COUNTS }) => void = () => {};
    dueMock.mockReturnValueOnce(new Promise((resolve) => (old = resolve)));
    act(() => void result.current.reload());
    dueMock.mockResolvedValueOnce({ cards: [card("b")], counts: COUNTS });
    await act(async () => result.current.grade("good"));
    await act(async () => old({ cards: [card("a"), card("b")], counts: COUNTS }));

    expect(result.current.current?.id).toBe("b");
  });

  it("does not grade a card whose answer has not been shown", async () => {
    dueMock.mockResolvedValue({ cards: [card("a")], counts: COUNTS });
    const { result } = renderHook(() => useStudySession());
    await waitFor(() => expect(result.current.loading).toBe(false));

    await act(async () => {
      await result.current.grade("easy");
    });

    expect(reviewMock).not.toHaveBeenCalled();
    expect(result.current.current?.id).toBe("a");
  });

  it("keeps the card and shows the error when a review fails, and lets the grade be tried again", async () => {
    dueMock.mockResolvedValue({ cards: [card("a"), card("b")], counts: COUNTS });
    reviewMock.mockRejectedValueOnce(new Error("Study cards are unavailable. Please try again."));
    reviewMock.mockResolvedValueOnce(card("a"));
    const { result } = renderHook(() => useStudySession());
    await waitFor(() => expect(result.current.loading).toBe(false));

    act(() => result.current.reveal());
    await act(async () => {
      await result.current.grade("good");
    });

    expect(result.current.current?.id).toBe("a");
    expect(result.current.revealed).toBe(true);
    expect(result.current.error).toBe("Study cards are unavailable. Please try again.");

    await act(async () => {
      await result.current.grade("good");
    });

    expect(result.current.current?.id).toBe("b");
    expect(result.current.error).toBe("");
  });

  it("ignores a second grade while the first is still being sent", async () => {
    dueMock.mockResolvedValue({ cards: [card("a"), card("b")], counts: COUNTS });
    let finish: (c: StudyCard) => void = () => undefined;
    reviewMock.mockReturnValue(new Promise((resolve) => (finish = resolve)));
    const { result } = renderHook(() => useStudySession());
    await waitFor(() => expect(result.current.loading).toBe(false));
    act(() => result.current.reveal());

    let first: Promise<void> = Promise.resolve();
    act(() => {
      first = result.current.grade("good");
      void result.current.grade("easy");
    });
    await act(async () => {
      finish(card("a"));
      await first;
    });

    expect(reviewMock).toHaveBeenCalledTimes(1);
    expect(result.current.current?.id).toBe("b");
  });

  it("says so when loading fails and has no card", async () => {
    dueMock.mockRejectedValue(new Error("Study cards are unavailable. Please try again."));

    const { result } = renderHook(() => useStudySession());
    await waitFor(() => expect(result.current.loading).toBe(false));

    expect(result.current.current).toBeNull();
    expect(result.current.error).toMatch(/unavailable/i);
  });
});
