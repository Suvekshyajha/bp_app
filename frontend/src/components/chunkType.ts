// A short label for an excerpt that is not plain text ("" for plain text)
const LABELS: Record<string, string> = {
  table: "table",
  ocr: "scanned page",
  image_caption: "figure caption",
};

export function chunkTypeLabel(type?: string): string {
  return (type && LABELS[type]) || "";
}
