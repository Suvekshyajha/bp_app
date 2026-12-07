import { describe, expect, it } from "vitest";
import { askAboutEntry, askAboutTopic, askSummary } from "./journalAsk";

describe("questions handed to the chat", () => {
  it("names the day as YYYY-MM-DD and the journal", () => {
    expect(askAboutEntry("2026-03-05")).toBe("Summarize my journal entry from 2026-03-05");
  });

  it("asks for a week or a month", () => {
    expect(askSummary("week")).toBe("Summarize my journal entries this week");
    expect(askSummary("month")).toBe("Summarize my journal entries this month");
  });

  it("asks about a topic without quotes or question marks inside it", () => {
    expect(askAboutTopic('  the "big" trip?  ')).toBe("What did I write in my journal about the big trip?");
  });
});
