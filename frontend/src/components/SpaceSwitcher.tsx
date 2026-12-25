import { useState } from "react";
import { useSpace } from "../hooks/useSpace";
import { ManageSpaces } from "./ManageSpaces";

// Which space the page shows. Switching waits while an answer is being written, since it opens another chat.
export function SpaceSwitcher({ disabled = false }: { disabled?: boolean }) {
  const { spaces, active, setActive } = useSpace();
  const [managing, setManaging] = useState(false);

  return (
    <div className="space-switcher">
      <label>
        <span>Space</span>
        <select value={active ?? ""} disabled={disabled} onChange={(event) => setActive(event.target.value || null)}>
          <option value="">All spaces</option>
          {spaces.map((space) => <option key={space.id} value={space.id}>{space.name}</option>)}
        </select>
      </label>
      <button type="button" className="doc-link" disabled={disabled} onClick={() => setManaging(true)}>
        {spaces.length === 0 ? "Create a space" : "Manage spaces"}
      </button>
      <ManageSpaces open={managing} onClose={() => setManaging(false)} />
    </div>
  );
}
