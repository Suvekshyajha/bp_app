import { NotFoundError } from "../api";

// The server's own words for a failure, or `fallback` when it only sent a status code
export function failureText(failure: unknown, fallback: string): string {
  if (!(failure instanceof Error) || failure instanceof NotFoundError || failure instanceof TypeError) return fallback;
  return failure.message.startsWith("HTTP ") ? fallback : failure.message;
}
