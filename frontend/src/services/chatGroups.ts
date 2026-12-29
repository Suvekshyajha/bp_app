import type { Conversation } from "../types";

const NAMES = ["Today", "Yesterday", "Last 7 days", "Last 30 days", "Older"] as const;

// Whole days between two moments, by the calendar of this device (a day with a clock change still counts as one)
function daysAgo(then: Date, now: Date): number {
  const day = (date: Date) => Date.UTC(date.getFullYear(), date.getMonth(), date.getDate());

  return Math.round((day(now) - day(then)) / 86_400_000);
}

// The chats under the day they were last used. Their order stays as it is, and a group with no chat is left out.
export function chatGroups(conversations: Conversation[], now: Date = new Date()): { name: string; chats: Conversation[] }[] {
  const groups = NAMES.map((name) => ({ name, chats: [] as Conversation[] }));

  for (const conversation of conversations) {
    const days = daysAgo(new Date(conversation.updatedAt), now);
    // A clock that is a little behind the server's gives a day in the future: that is today. No readable date: Older.
    const at = Number.isNaN(days) ? 4 : days <= 0 ? 0 : days === 1 ? 1 : days < 7 ? 2 : days < 30 ? 3 : 4;
    groups[at].chats.push(conversation);
  }

  return groups.filter((group) => group.chats.length > 0);
}
