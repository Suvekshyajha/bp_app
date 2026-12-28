import { afterEach, describe, expect, it, vi } from "vitest";
import {
  NotFoundError,
  UnauthorizedError,
  askNotes,
  createCard,
  deleteCard,
  generateCards,
  getCards,
  getDueCards,
  getStudyCounts,
  makeGuide,
  makeQuiz,
  markAnswer,
  reviewCard,
  updateCard,
} from "./api";
import { API_BASE_URL } from "./config";
import { localToday } from "./services/localDay";

function mockFetch(status: number, body: unknown = {}) {
  const fetchMock = vi.fn().mockResolvedValue({
    ok: status >= 200 && status < 300,
    status,
    json: () => Promise.resolve(body),
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

afterEach(() => vi.unstubAllGlobals());

const SERVER_CARD = {
  id: "c1", document_id: "d1", source_name: "Notes.pdf", chunk_index: 2, page: 4,
  passage: "The passage.", question: "Q?", answer: "A.", due_on: "2026-12-24", interval_days: 0, reps: 0, lapses: 0,
  topic: "Cells", origin: "notes",
};

describe("localToday", () => {
  it("is the calendar day on the device, not the UTC day", () => {
    // 23:30 on 24 December in local time, whatever zone the tests run in
    expect(localToday(new Date(2026, 11, 24, 23, 30))).toBe("2026-12-24");
    expect(localToday(new Date(2026, 0, 5, 0, 5))).toBe("2026-01-05");
  });
});

describe("Study api", () => {
  it("asks for the due cards with the device's day and maps the fields", async () => {
    const fetchMock = mockFetch(200, { cards: [SERVER_CARD], counts: { total: 3, due: 2, new: 1, reviewed_today: 1 } });

    const found = await getDueCards("2026-12-24", 7);

    expect(fetchMock.mock.calls[0][0]).toBe(API_BASE_URL + "/api/study/cards/due?today=2026-12-24&limit=7");
    expect(found.cards[0]).toEqual({
      id: "c1", documentId: "d1", sourceName: "Notes.pdf", chunkIndex: 2, page: 4,
      passage: "The passage.", question: "Q?", answer: "A.", dueOn: "2026-12-24", reps: 0,
      topic: "Cells", origin: "notes",
    });
    expect(found.counts).toEqual({ total: 3, due: 2, new: 1, reviewedToday: 1 });
  });

  it("keeps a missing page as null", async () => {
    mockFetch(200, { cards: [{ ...SERVER_CARD, page: null }], counts: { total: 1, due: 1, new: 1, reviewed_today: 0 } });

    expect((await getDueCards("2026-12-24")).cards[0].page).toBeNull();
  });

  it("reads the counts", async () => {
    mockFetch(200, { total: 5, due: 0, new: 2, reviewed_today: 3 });

    expect(await getStudyCounts("2026-12-24")).toEqual({ total: 5, due: 0, new: 2, reviewedToday: 3 });
  });

  it("sends a review as a POST with the grade and the day", async () => {
    const fetchMock = mockFetch(200, SERVER_CARD);

    await reviewCard("c1", "good", "2026-12-24");

    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe(API_BASE_URL + "/api/study/cards/c1/review");
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body)).toEqual({ grade: "good", today: "2026-12-24" });
  });

  it("lists a document's cards and deletes one", async () => {
    const fetchMock = mockFetch(200, { cards: [SERVER_CARD] });
    expect((await getCards("d1"))[0].question).toBe("Q?");
    await getCards();
    expect(fetchMock.mock.calls.map((c) => c[0])).toEqual([
      API_BASE_URL + "/api/study/cards?document_id=d1", API_BASE_URL + "/api/study/cards",
    ]);

    const del = mockFetch(204);
    await deleteCard("c1");
    expect(del.mock.calls[0][1].method).toBe("DELETE");
  });

  it("generates cards and reports what was saved", async () => {
    const fetchMock = mockFetch(200, { saved: 4, skipped: 1, document_names: ["Notes.pdf"] });

    const result = await generateCards(["d1", "d2"], 8, "2026-12-24");

    expect(fetchMock.mock.calls[0][0]).toBe(API_BASE_URL + "/api/study/generate");
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({ document_ids: ["d1", "d2"], count: 8, today: "2026-12-24" });
    expect(result).toEqual({ saved: 4, skipped: 1, documentNames: ["Notes.pdf"] });
  });

  it.each([
    [404, { detail: "That document was not found, or it has too little text." }, "That document was not found, or it has too little text."],
    [422, { detail: "Could not make questions from this document." }, "Could not make questions from this document."],
    [503, { detail: "Questions could not be made just now. Please try again." }, "Questions could not be made just now. Please try again."],
    [429, { detail: "Too many question sets. Try again in 60 seconds." }, "Too many question sets. Try again in 60 seconds."],
  ])("gives the server's plain text for a %i when generating", async (status, body, text) => {
    mockFetch(status, body);

    await expect(generateCards(["d1"], 5, "2026-12-24")).rejects.toThrow(text);
    await expect(askNotes({ question: "Q?", documentIds: ["d1"] })).rejects.toThrow(text);
  });

  it("asks about the notes alone unless told otherwise, and maps the answer", async () => {
    const source = { id: "p1", payload: { document_id: "d1", filename: "Notes.pdf" } };
    const fetchMock = mockFetch(200, {
      covered: true, answer: "A [C1].", sources: [source], extra: "More.", extra_kind: "ai", extra_sources: [],
    });

    const found = await askNotes({ question: "Q?", documentIds: ["d1"] });
    await askNotes({ question: "Q?", documentIds: ["d1"], extra: "web", onlyExtra: true, earlier: [{ question: "P?", answer: "B" }] });

    expect(fetchMock.mock.calls.map((c) => JSON.parse(c[1].body))).toEqual([
      { question: "Q?", document_ids: ["d1"], extra: "", only_extra: false, earlier: [] },
      { question: "Q?", document_ids: ["d1"], extra: "web", only_extra: true, earlier: [{ question: "P?", answer: "B" }] },
    ]);
    expect(found).toEqual({ covered: true, answer: "A [C1].", sources: [source], extra: "More.", extraKind: "ai", extraSources: [] });
  });

  it("tells the hourly limit in minutes", async () => {
    mockFetch(429, { detail: "Too many sets of flashcards, quizzes and guides. Please wait 3120 seconds and try again." });

    await expect(makeQuiz(["d1"], 5, "choice")).rejects.toThrow(/hourly limit.*about 52 minutes\./);
  });

  it("makes a quiz and a study guide and maps them", async () => {
    const question = { topic: "", question: "Q?", options: ["a", "b", "c", "d"], correct: 2, reason: "", passage: "P.", page: null, answer: "", points: [] };
    const quizMock = mockFetch(200, { questions: [{ ...question, document_name: "Notes.pdf" }] });
    expect(await makeQuiz(["d1"], 5, "choice")).toEqual([{ ...question, documentName: "Notes.pdf" }]);
    expect([quizMock.mock.calls[0][0], JSON.parse(quizMock.mock.calls[0][1].body)]).toEqual([
      API_BASE_URL + "/api/study/quiz", { document_ids: ["d1"], count: 5, kind: "choice" },
    ]);

    const guideMock = mockFetch(200, { guide: "### A", sources: [], document_names: ["Notes.pdf"], partial: true });
    expect(await makeGuide(["d1"])).toEqual({ guide: "### A", sources: [], documentNames: ["Notes.pdf"], partial: true });
    expect(guideMock.mock.calls[0][0]).toBe(API_BASE_URL + "/api/study/guide");
  });

  it("sends a short answer to be marked", async () => {
    const fetchMock = mockFetch(200, { there: [1] });
    expect(await markAnswer("Why?", ["Light", "Water"], "Water")).toEqual([1]);
    expect([fetchMock.mock.calls[0][0], JSON.parse(fetchMock.mock.calls[0][1].body)]).toEqual([
      API_BASE_URL + "/api/study/quiz/mark", { question: "Why?", points: ["Light", "Water"], answer: "Water" },
    ]);
  });

  it("saves a new card and says when it was already there", async () => {
    const card = { question: "Q?", answer: "A.", topic: "", origin: "own" as const };
    const fetchMock = mockFetch(200, { saved: 1 });
    expect(await createCard(card, "2026-12-24")).toBe(true);
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({ ...card, today: "2026-12-24" });

    mockFetch(200, { saved: 0 });
    expect(await createCard(card, "2026-12-24")).toBe(false);
  });

  it("edits a card with only its texts", async () => {
    const fetchMock = mockFetch(200, SERVER_CARD);

    const after = await updateCard("c1", { question: "Q?", answer: "A.", topic: "Cells" });

    expect(fetchMock.mock.calls[0][0]).toBe(API_BASE_URL + "/api/study/cards/c1");
    expect(fetchMock.mock.calls[0][1].method).toBe("PUT");
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({ question: "Q?", answer: "A.", topic: "Cells" });
    expect(after.topic).toBe("Cells");
  });

  it("turns 401 into UnauthorizedError and a missing card into NotFoundError", async () => {
    mockFetch(401);
    await expect(getDueCards("2026-12-24")).rejects.toBeInstanceOf(UnauthorizedError);

    mockFetch(404);
    await expect(reviewCard("c1", "easy", "2026-12-24")).rejects.toBeInstanceOf(NotFoundError);
  });
});
