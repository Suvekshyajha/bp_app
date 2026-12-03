// Early, friendly checks before a file is sent. The server checks again, so
// these only save the user a round trip. Keep them in line with the
// orchestrator's MAX_UPLOAD_MB and ALLOWED_EXTENSIONS.
const configured = Number(import.meta.env.VITE_MAX_UPLOAD_MB);

export const MAX_UPLOAD_MB =
  Number.isFinite(configured) && configured > 0 ? configured : 10;

export const ACCEPTED_EXTENSIONS = [".pdf", ".docx", ".txt", ".md", ".png", ".jpg", ".jpeg", ".webp"];
export const IMAGE_EXTENSIONS = [".png", ".jpg", ".jpeg", ".webp"];

// The server accepts at most 5 document ids per message
export const MAX_SELECTED_DOCUMENTS = 5;

// The ingestion service's defaults (MAX_PDF_MB and so on)
const TYPE_LIMITS_MB: Record<string, number> = { pdf: 10, docx: 5, txt: 2, md: 2, image: 5 };
export const MAX_TOTAL_MB = 100;

// No type may go past the limit for every file
const limitFor = (type: string) => Math.min(TYPE_LIMITS_MB[type], MAX_UPLOAD_MB);

export const LIMITS_TEXT =
  `PDF up to ${limitFor("pdf")} MB · DOCX up to ${limitFor("docx")} MB · ` +
  (limitFor("txt") === limitFor("md")
    ? `TXT and MD up to ${limitFor("txt")} MB`
    : `TXT up to ${limitFor("txt")} MB · MD up to ${limitFor("md")} MB`) +
  ` · Pictures up to ${limitFor("image")} MB`;

// Returns a message when the file should not be sent, or null when it is fine.
// `usedBytes` is the size of the documents the user already keeps.
export function checkFile(
  file: { name: string; size: number },
  usedBytes = 0,
): string | null {
  const name = file.name.toLowerCase();

  if (!ACCEPTED_EXTENSIONS.some((extension) => name.endsWith(extension))) {
    return "Only .pdf, .docx, .txt, .md, .png, .jpg and .webp files are accepted.";
  }
  if (file.size === 0) return "The file is empty.";
  const extension = name.slice(name.lastIndexOf("."));
  const type = IMAGE_EXTENSIONS.includes(extension) ? "image" : extension.slice(1);
  if (file.size > TYPE_LIMITS_MB[type] * 1024 * 1024) {
    return `${type === "image" ? "Picture" : type.toUpperCase()} files can be at most ${TYPE_LIMITS_MB[type]} MB.`;
  }
  if (file.size > MAX_UPLOAD_MB * 1024 * 1024) {
    return `File is larger than ${MAX_UPLOAD_MB} MB.`;
  }
  if (usedBytes + file.size > MAX_TOTAL_MB * 1024 * 1024) {
    return `Not enough space: you can keep at most ${MAX_TOTAL_MB} MB. Delete a document first.`;
  }
  return null;
}
