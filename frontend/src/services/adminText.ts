// Words and checks for the administrator's Usage page. Plain functions, so they are easy to test.

import type { AdminUser } from "../types";

export function usageText(user: AdminUser, dailyLimit: number): string {
  return `${user.messagesToday} of ${dailyLimit}`;
}

// How full today's allowance is, 0 to 1, for the bar
export function usageShare(user: AdminUser, dailyLimit: number): number {
  if (dailyLimit <= 0) return 0;
  return Math.min(1, Math.max(0, user.messagesToday / dailyLimit));
}

export function statusText(user: AdminUser): string {
  if (user.isBlocked) return "Blocked";
  if (user.mustChangePassword) return "Must change password";
  return "Active";
}

// Newest trouble first: blocked accounts on top, then the busiest, then by e-mail
export function sortUsers(users: AdminUser[]): AdminUser[] {
  return [...users].sort(
    (a, b) =>
      Number(b.isBlocked) - Number(a.isBlocked) ||
      b.messagesToday - a.messagesToday ||
      a.email.localeCompare(b.email),
  );
}

export function filterUsers(users: AdminUser[], query: string): AdminUser[] {
  const wanted = query.trim().toLowerCase();
  if (!wanted) return users;
  return users.filter((user) => user.email.toLowerCase().includes(wanted) || user.username.toLowerCase().includes(wanted));
}
