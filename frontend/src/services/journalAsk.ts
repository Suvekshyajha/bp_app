// Questions the Journal page hands to the chat. The chat service reads a
// question about the journal by rules (journal_dates.read_question), so each
// one is worded to be understood: a named day as YYYY-MM-DD, "my journal", and
// no other date words.

export type SummaryPeriod = "week" | "month";

export const askAboutEntry = (day: string): string =>
  `Summarize my journal entry from ${day}`;

export const askSummary = (period: SummaryPeriod): string =>
  `Summarize my journal entries this ${period}`;

// Quotes and question marks inside the words are dropped so they cannot end
// or change the question
export const askAboutTopic = (words: string): string => {
  const clean = words.replace(/[?"“”]/g, " ").split(/\s+/).filter(Boolean).join(" ");
  return `What did I write in my journal about ${clean}?`;
};
