import { useState } from "react";
import { useSpace } from "../hooks/useSpace";
import { PencilIcon, PlusIcon } from "./Icons";
import { ManageSpaces } from "./ManageSpaces";

// Which space the page shows. Switching waits while an answer is being written, since it opens another chat.
export function SpaceSwitcher({ disabled = false }: { disabled?: boolean }) {
  const { spaces, active, setActive } = useSpace();
  const [managing, setManaging] = useState(false);

  const manage = spaces.length === 0 ? "Create a space" : "Manage spaces";

  return (
    <div className="space-switcher">
      <label>
        <span>Space</span>
        <select value={active ?? ""} disabled={disabled} onChange={(event) => setActive(event.target.value || null)}>
          <option value="">All spaces</option>
          {spaces.map((space) => <option key={space.id} value={space.id}>{space.name}</option>)}
        </select>
      </label>
      <button type="button" aria-label={manage} title={manage} disabled={disabled} onClick={() => setManaging(true)}>
        {spaces.length === 0 ? <PlusIcon /> : <PencilIcon />}
      </button>
      <ManageSpaces open={managing} onClose={() => setManaging(false)} />
    </div>
  );
}
