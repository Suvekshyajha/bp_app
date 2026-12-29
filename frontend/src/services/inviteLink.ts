export type InviteLink = { code: string; email: string };

// What a personal invite link holds after its # (/signup#invite=...&email=...). The browser sends that part nowhere.
export function readInvite(hash: string): InviteLink {
  const parts = new URLSearchParams(hash.replace(/^#/, ""));

  return { code: (parts.get("invite") ?? "").slice(0, 200), email: (parts.get("email") ?? "").slice(0, 254) };
}
