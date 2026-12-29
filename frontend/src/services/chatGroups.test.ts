import { describe, expect, it } from "vitest";
import type { Conversation } from "../types";
import { chatGroups } from "./chatGroups";

const now = new Date(2026, 11, 29, 0, 30); // half past midnight, local time
const chat = (id: string, date: Date | string): Conversation => {
  const at = typeof date === "string" ? date : date.toISOString();
  return { id, title: id, createdAt: at, updatedAt: at };
};
const read = (chats: Conversation[]) => chatGroups(chats, now).map((group) => [group.name, group.chats.map((one) => one.id)]);

describe("chatGroups", () => {
  it("counts calendar days, not 24 hours", () => {
    expect(read([chat("a", new Date(2026, 11, 29, 0, 5)), chat("b", new Date(2026, 11, 28, 23, 50)), chat("c", new Date(2026, 11, 27, 12))]))
      .toEqual([["Today", ["a"]], ["Yesterday", ["b"]], ["Last 7 days", ["c"]]]);
  });

  it("draws the lines at 7 and 30 days", () => {
    const back = (days: number) => new Date(2026, 11, 29 - days, 12);
    expect(read([chat("6", back(6)), chat("7", back(7)), chat("29", back(29)), chat("30", back(30))]))
      .toEqual([["Last 7 days", ["6"]], ["Last 30 days", ["7", "29"]], ["Older", ["30"]]]);
  });

  it("loses no chat: a date ahead is today, an unreadable one is older", () => {
    expect(read([chat("ahead", new Date(2026, 11, 30)), chat("odd", "")])).toEqual([["Today", ["ahead"]], ["Older", ["odd"]]]);
    expect(chatGroups([], now)).toEqual([]);
  });
});
