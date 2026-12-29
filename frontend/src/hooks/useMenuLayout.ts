import { useCallback, useState, useSyncExternalStore } from "react";
import { safeGetJson, safeSetJson } from "../services/storage";

const ROOMY = "(min-width: 1101px)";

function watch(changed: () => void) {
  const query = window.matchMedia?.(ROOMY);
  query?.addEventListener?.("change", changed);

  return () => query?.removeEventListener?.("change", changed);
}

const isRoomy = () => window.matchMedia?.(ROOMY)?.matches ?? true;

// A yes or no this browser remembers about how the menu looks
export function useKept(key: string): [boolean, (value: boolean) => void] {
  const [on, setOn] = useState(() => safeGetJson<boolean>(key) === true);

  const keep = useCallback((value: boolean) => {
    setOn(value);
    safeSetJson(key, value);
  }, [key]);

  return [on, keep];
}

// The strip of pages, widened to full names or not. Only a wide window has the room for that.
export function useWideMenu() {
  const roomy = useSyncExternalStore(watch, isRoomy);
  const [wanted, setWanted] = useKept("menuWide");

  return { roomy, wide: roomy && wanted, setWide: setWanted };
}
