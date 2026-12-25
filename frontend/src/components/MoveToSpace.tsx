import { useState } from "react";
import { UnauthorizedError, moveConversation, moveDocument, moveJournalEntry, moveTrackerList } from "../api";
import { useSpace } from "../hooks/useSpace";
import { failureText } from "../services/failureText";
import { FolderIcon } from "./Icons";

const MOVES = { chat: moveConversation, document: moveDocument, list: moveTrackerList, entry: moveJournalEntry };

// Puts one item in a space, or in none. Not shown while the user has no spaces. `compact` is an icon only.
export function MoveToSpace({ kind, id, name, spaceId, onMoved, onError, compact = false, disabled = false }: {
  kind: keyof typeof MOVES;
  id: string;
  name: string;
  spaceId?: string | null;
  onMoved: (spaceId: string | null) => void;
  onError: (message: string) => void;
  compact?: boolean;
  disabled?: boolean;
}) {
  const { spaces, refresh } = useSpace();
  const [moving, setMoving] = useState(false);

  if (spaces.length === 0) return null;

  const move = async (target: string | null) => {
    setMoving(true);

    try {
      await MOVES[kind](id, target);
      onMoved(target);
    } catch (failure) {
      if (!(failure instanceof UnauthorizedError)) onError(failureText(failure, "That could not be moved. Please try again."));
      void refresh(); // the space may be gone, or the session ended
    } finally {
      setMoving(false);
    }
  };

  return (
    <label className={"space-move" + (compact ? " is-compact" : "")} title="Move to a space">
      <FolderIcon />
      <select
        aria-label={"Move " + name + " to a space"}
        // The space it was in may have been deleted
        value={spaces.some((space) => space.id === spaceId) ? spaceId! : ""}
        disabled={disabled || moving}
        onChange={(event) => void move(event.target.value || null)}
      >
        <option value="">No space</option>
        {spaces.map((space) => <option key={space.id} value={space.id}>{space.name}</option>)}
      </select>
    </label>
  );
}
