import { useEffect, useRef, useState, type FormEvent } from "react";
import { ask } from "../services/confirm";
import { createSpace, deleteSpace, renameSpace } from "../api";
import { useSpace } from "../hooks/useSpace";
import { failureText } from "../services/failureText";
import type { Space } from "../types";
import { TrashIcon } from "./Icons";

const MAX_NAME = 40;
const tidy = (name: string) => name.trim().replace(/\s+/g, " ");

// Create, rename and delete spaces, in a window over the page
export function ManageSpaces({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { spaces, refresh } = useSpace();
  const box = useRef<HTMLDialogElement>(null);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    const dialog = box.current;
    if (!dialog || dialog.open === open) return;

    if (open) {
      if (dialog.showModal) dialog.showModal();
      else dialog.setAttribute("open", ""); // no modal support (jsdom)
    } else if (dialog.close) dialog.close();
    else dialog.removeAttribute("open");
  }, [open]);

  // True when it worked. The list is read again either way: a space may be gone already.
  const run = async (work: () => Promise<unknown>): Promise<boolean> => {
    setBusy(true);
    setError("");
    let done = true;

    try {
      await work();
    } catch (failure) {
      done = false;
      setError(failureText(failure, "That did not work. Please try again."));
    }

    await refresh(); // also notices a session that ended
    setBusy(false);
    return done;
  };

  const create = async (event: FormEvent) => {
    event.preventDefault();
    if (tidy(name) && !busy && (await run(() => createSpace(tidy(name))))) setName("");
  };

  const remove = async (space: Space) => {
    if (await ask({ title: `Delete the space "${space.name}"?`, text: "Its documents, chats, lists and journal entries stay, in no space.", action: "Delete", danger: true })) {
      void run(() => deleteSpace(space.id));
    }
  };

  return (
    <dialog ref={box} className="space-dialog" aria-label="Your spaces" onClose={onClose}>
      <h2>Your spaces</h2>
      <p>A space keeps the documents, chats, lists and journal entries of one subject together. A chat in a space searches only that space.</p>

      {spaces.length > 0 && (
        <ul>
          {spaces.map((space) => (
            // Named by its text too, so a rename starts the field afresh
            <li key={space.id + space.name}>
              <SpaceRow space={space} busy={busy} onRename={(text) => run(() => renameSpace(space.id, text))} onDelete={() => void remove(space)} />
            </li>
          ))}
        </ul>
      )}

      <form onSubmit={(event) => void create(event)}>
        <label htmlFor="new-space-name">New space name</label>
        <div className="space-row">
          <input id="new-space-name" type="text" maxLength={MAX_NAME} autoComplete="off" placeholder="Semester exams"
            value={name} disabled={busy} onChange={(event) => setName(event.target.value)} />
          <button type="submit" className="lib-upload" disabled={busy || !tidy(name)}>Create</button>
        </div>
      </form>

      {error && <p className="memory-error" role="alert">{error}</p>}
      <button type="button" className="lib-open" onClick={onClose}>Close</button>
    </dialog>
  );
}

function SpaceRow({ space, busy, onRename, onDelete }: {
  space: Space; busy: boolean; onRename: (name: string) => Promise<boolean>; onDelete: () => void;
}) {
  const [text, setText] = useState(space.name);
  const changed = tidy(text) !== "" && tidy(text) !== space.name;

  return (
    <form className="space-row" onSubmit={(event) => { event.preventDefault(); if (changed && !busy) void onRename(tidy(text)); }}>
      <input type="text" aria-label={"Name of " + space.name} maxLength={MAX_NAME} autoComplete="off"
        value={text} disabled={busy} onChange={(event) => setText(event.target.value)} />
      {changed && <button type="submit" className="lib-open" aria-label={"Save the name of " + space.name} disabled={busy}>Save</button>}
      <button type="button" className="doc-delete" aria-label={"Delete " + space.name} title="Delete space" disabled={busy} onClick={onDelete}>
        <TrashIcon />
      </button>
    </form>
  );
}
