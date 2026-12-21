// The checks on a new password that need no server. The server checks them again (and also
// refuses a password that is too common), so these only save a round trip and say what is wrong.

export const MIN_PASSWORD_CHARS = 8;
export const MAX_PASSWORD_CHARS = 1024; // the same limit as the server

export function checkNewPassword(current: string, next: string, confirm: string): string {
  if (next.length < MIN_PASSWORD_CHARS) return `Use at least ${MIN_PASSWORD_CHARS} characters for the new password.`;
  if (next.length > MAX_PASSWORD_CHARS) return "That password is too long.";
  if (next === current) return "Choose a password that is different from your current one.";
  if (next !== confirm) return "The two new passwords do not match.";
  return "";
}

// What to tell the user once the password was changed
export function changedMessage(signedOutDevices: number): string {
  if (signedOutDevices <= 0) return "Password changed. You were not signed in on any other device.";
  if (signedOutDevices === 1) return "Password changed. Your other device was signed out.";
  return `Password changed. Your ${signedOutDevices} other devices were signed out.`;
}
