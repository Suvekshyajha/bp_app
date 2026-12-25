import type { Dispatch, SetStateAction } from "react";
import { clearTrackerList, createTrackerList, deleteTrackerList, renameTrackerList } from "../api";
import type { TrackerList } from "../types";
import { ask } from "../services/confirm";

// Making, renaming, emptying and deleting a list of the Tracker. The first two give back what went wrong, or null.
export function useListActions({ active, lists, setLists, selected, choose, openFirst, signedOut, setError, setNotice, reloadLists, onCleared }: {
  active: string | null;
  lists: TrackerList[] | null;
  setLists: Dispatch<SetStateAction<TrackerList[] | null>>;
  selected: TrackerList | null;
  choose: (id: string | null) => void;
  openFirst: (lists: TrackerList[]) => string | null;
  signedOut: (failure: unknown) => boolean;
  setError: (text: string) => void;
  setNotice: (text: string) => void;
  reloadLists: () => void;
  onCleared: () => void;
}) {
  const createList = async (name: string, newKind: TrackerList["kind"], checklist: boolean): Promise<string | null> => {
    try {
      const made = active
        ? await createTrackerList(name, newKind, checklist, active)
        : checklist ? await createTrackerList(name, newKind, true) : await createTrackerList(name, newKind);

      setLists((current) => [...(current ?? []), made]);
      choose(made.id);

      return null;
    } catch (failure) {
      if (signedOut(failure)) return null;

      return failure instanceof Error ? failure.message : "Could not create the list.";
    }
  };

  const renameList = async (name: string): Promise<string | null> => {
    if (!selected) return null;

    try {
      const renamed = await renameTrackerList(selected.id, name);

      setLists((current) => (current ?? []).map((item) => (item.id === renamed.id ? { ...item, name: renamed.name } : item)));

      return null;
    } catch (failure) {
      if (signedOut(failure)) return null;

      return failure instanceof Error ? failure.message : "Could not rename the list.";
    }
  };

  const removeList = async () => {
    if (!selected) return;
    if (!(await ask({ title: `Delete the list "${selected.name}" and all its records?`, text: "This cannot be undone.", action: "Delete", danger: true }))) return;

    setError("");
    setNotice("");

    try {
      await deleteTrackerList(selected.id);

      const rest = (lists ?? []).filter((item) => item.id !== selected.id);

      setLists(rest);
      choose(openFirst(rest));
      setNotice("List deleted.");
      reloadLists(); // deleting the main list gives that role to another
    } catch (failure) {
      if (!signedOut(failure)) setError(failure instanceof Error ? failure.message : "Could not delete the list.");
    }
  };

  const clearList = async () => {
    if (!selected || selected.count === 0) return;

    const what = selected.count === 1 ? "the 1 record" : `all ${selected.count} records`;
    if (!(await ask({ title: `Delete ${what} in "${selected.name}"?`, text: "The list stays. This cannot be undone.", action: "Delete", danger: true }))) return;

    setError("");
    setNotice("");

    try {
      await clearTrackerList(selected.id);
      setNotice("All records deleted.");
      onCleared();
      reloadLists();
    } catch (failure) {
      if (!signedOut(failure)) setError(failure instanceof Error ? failure.message : "Could not delete the records.");
    }
  };

  return { createList, renameList, removeList, clearList };
}
