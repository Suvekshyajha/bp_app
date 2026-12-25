import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { DocumentInfo } from "../types";

// The documents ticked for the next question, and the window they are ticked in
export function useChosenDocuments(documents: DocumentInfo[], active: string | null) {
  // The documents to choose from. One that is ticked stays ticked in any space.
  const listedDocuments = active ? documents.filter((d) => d.spaceId === active) : documents;

  // The documents the user ticked. Only ready documents count, so a document
  // that was deleted or is not ready is dropped here without extra bookkeeping.
  const [pickedDocIds, setPickedDocIds] = useState<readonly string[]>([]);

  const selectedDocIds = useMemo(() => {
    const ready = new Set(
      documents.filter((d) => d.status === "ready").map((d) => d.id),
    );
    return pickedDocIds.filter((id) => ready.has(id));
  }, [documents, pickedDocIds]);

  const toggleDocument = useCallback((id: string) => {
    setPickedDocIds((current) =>
      current.includes(id)
        ? current.filter((x) => x !== id)
        : [...current, id],
    );
  }, []);

  // The documents each question was sent with, so retry, edit and regenerate
  // use the same ones after the chat box has been cleared. Kept until a reload.
  const messageDocsRef = useRef(new Map<string, readonly string[]>());

  const [docsOpen, setDocsOpen] = useState(false);
  const composerRef = useRef<HTMLDivElement>(null);

  // Esc or a click outside the chat box closes the documents popover
  useEffect(() => {
    if (!docsOpen) return;

    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setDocsOpen(false);
    };

    const onPointer = (event: MouseEvent) => {
      if (
        composerRef.current &&
        !composerRef.current.contains(event.target as Node)
      ) {
        setDocsOpen(false);
      }
    };

    document.addEventListener("keydown", onKey);
    document.addEventListener("mousedown", onPointer);

    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("mousedown", onPointer);
    };
  }, [docsOpen]);

  return { listedDocuments, selectedDocIds, setPickedDocIds, toggleDocument, messageDocsRef, docsOpen, setDocsOpen, composerRef };
}
