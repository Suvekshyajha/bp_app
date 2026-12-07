// The user's own labels on an entry. The same tidy-up the server does.

export const MAX_TAGS = 5;
export const MAX_TAG_CHARS = 30;

// No #, lower case, one space between words
export const normalizeTag = (raw: string): string =>
  raw.replace(/^#+/, "").trim().replace(/\s+/g, " ").toLowerCase().slice(0, MAX_TAG_CHARS);
