// What a user can say about a flashcard or an answer. Fixed words only: there is no box to write in, so nothing
// anyone types can reach the AI this way. The server knows the same list.
export type RatedKind = "card" | "answer";
export type Rating = "up" | "down" | "";
export type RatingReason = "wrong" | "incomplete" | "unclear" | "off_topic" | "bad_source" | "too_easy" | "too_hard";

const SHARED: { value: RatingReason; label: string }[] = [
  { value: "wrong", label: "Wrong" },
  { value: "incomplete", label: "Incomplete" },
  { value: "unclear", label: "Hard to understand" },
];

export const RATING_REASONS: Record<RatedKind, { value: RatingReason; label: string }[]> = {
  card: [
    ...SHARED,
    { value: "off_topic", label: "Not important" },
    { value: "bad_source", label: "Wrong source" },
    { value: "too_easy", label: "Too easy" },
    { value: "too_hard", label: "Too hard" },
  ],
  answer: [
    ...SHARED,
    { value: "off_topic", label: "Off topic" },
    { value: "bad_source", label: "Wrong source" },
    { value: "too_easy", label: "Too basic" },
    { value: "too_hard", label: "Too advanced" },
  ],
};
