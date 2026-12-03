// Shown at the top of a chat that continues another one
export function ContinuedFromLink({
  continuedFrom,
  title,
  onOpen,
}: {
  continuedFrom?: string | null;
  title?: string;
  onOpen: (conversationId: string) => void;
}) {
  if (!continuedFrom) return null;

  return (
    <button
      type="button"
      className="continued-from-link"
      onClick={() => onOpen(continuedFrom)}
    >
      {"Continued from: " + (title || "the earlier chat")}
    </button>
  );
}
