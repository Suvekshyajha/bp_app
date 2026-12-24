import type { StudyCard } from "../types";

export type CardSort = "newest" | "due" | "topic" | "question";

export const CARD_SORTS: { value: CardSort; label: string }[] = [
  { value: "newest", label: "Newest first" },
  { value: "due", label: "Due first" },
  { value: "topic", label: "Topic A to Z" },
  { value: "question", label: "Question A to Z" },
];

// The cards that hold every word of `search` (in the question, answer or topic), in the wanted order. "newest" is
// the order the server gave. `keep` always stays: a card that is being edited must not vanish.
export function arrangeCards(cards: StudyCard[], search: string, sort: CardSort, keep: string | null = null): StudyCard[] {
  const words = search.toLowerCase().split(/\s+/).filter(Boolean);
  const found = cards.filter((card) => {
    const text = (card.question + " " + card.answer + " " + card.topic).toLowerCase();
    return card.id === keep || words.every((word) => text.includes(word));
  });

  if (sort === "due") return found.sort((a, b) => (a.dueOn < b.dueOn ? -1 : a.dueOn > b.dueOn ? 1 : 0));
  if (sort === "question") return found.sort((a, b) => a.question.localeCompare(b.question));
  // Cards without a topic come last
  if (sort === "topic") {
    return found.sort((a, b) => Number(!a.topic) - Number(!b.topic) || a.topic.localeCompare(b.topic));
  }
  return found;
}

// Days are compared as text (YYYY-MM-DD), so a time zone cannot move them
export function dueText(dueOn: string, today: string): string {
  if (dueOn <= today) return "Due now";

  const [year, month, day] = dueOn.split("-").map(Number);
  const spoken = new Date(year, month - 1, day).toLocaleDateString(undefined, {
    day: "numeric", month: "short", ...(dueOn.slice(0, 4) === today.slice(0, 4) ? {} : { year: "numeric" }),
  });

  return "Next review " + spoken;
}
