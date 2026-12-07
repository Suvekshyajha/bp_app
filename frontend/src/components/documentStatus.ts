
export const STATUS_LABELS: Record<string, string> = {
  ready: "Ready",
  pending: "Queued",
  processing: "Processing",
  completed: "Ready",
  failed: "Failed",
  uploaded: "Queued",
};

export function describeDocumentError(error: unknown): string {
  const code =
    error instanceof Error
      ? error.message
      : typeof error === "string"
        ? error
        : "";

  const messages: Record<string, string> = {
    no_text: "No readable text found in this document.",
    unsupported_type: "This document type is not supported.",
    file_too_large: "The document is too large.",
    processing_failed: "The document could not be processed.",
  };

  return messages[code.toLowerCase()] ??
    "This document could not be processed.";
}

export function isBusy(status: string): boolean {
  return ["pending", "processing", "uploaded"].includes(
    status.toLowerCase()
  );
}

// Where a document is in the pipeline: the stage the worker reports, and how
// far along that is. The worker has no finer count than its five stages.
const STAGES: Record<string, { label: string; percent: number }> = {
  parsing: { label: "Reading the file", percent: 15 },
  analyzing: { label: "Planning how to split it", percent: 30 },
  chunking: { label: "Splitting into passages", percent: 50 },
  embedding: { label: "Indexing for search", percent: 75 },
  storing: { label: "Finishing up", percent: 95 },
};

export function describeProgress(
  status: string,
  stage?: string | null,
): { label: string; percent: number } {
  const known = stage ? STAGES[stage.toLowerCase()] : undefined;
  if (known) return known;
  if (status.toLowerCase() === "processing") return { label: "Processing", percent: 10 };
  return { label: "Waiting in the queue", percent: 3 };
}
