// The secret in a reset link: /reset-password#token=<secret>. It is after the #, so it is never sent to a server.

const TOKEN_PATTERN = /^[A-Za-z0-9_-]{20,200}$/; // what the server makes (URL-safe base64) and accepts

export function readResetToken(hash: string): string {
  const params = new URLSearchParams(hash.replace(/^#/, ""));
  const token = params.get("token") ?? "";

  return TOKEN_PATTERN.test(token) ? token : "";
}
