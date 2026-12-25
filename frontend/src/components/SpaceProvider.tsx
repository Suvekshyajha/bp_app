import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { UnauthorizedError, getSpaces } from "../api";
import { SpaceContext } from "../hooks/useSpace";
import { safeGet, safeRemove, safeSet } from "../services/storage";
import type { Space } from "../types";

// Loads the user's spaces and keeps the active one, remembered on this device per user. A space that no longer
// exists is dropped, which means All.
export function SpaceProvider({ userId, onAuthError, children }: {
  userId: string;
  onAuthError: () => void;
  children: ReactNode;
}) {
  const key = "activeSpace." + userId;
  const [spaces, setSpaces] = useState<Space[]>([]);
  const [chosen, setChosen] = useState<string | null>(() => safeGet(key));
  // With a space to go back to, the page waits for the list: it must not show everything first
  const [ready, setReady] = useState(chosen === null);
  const authErrorRef = useRef(onAuthError);

  useEffect(() => {
    authErrorRef.current = onAuthError;
  }, [onAuthError]);

  const setActive = useCallback((id: string | null) => {
    setChosen(id);
    if (id === null) safeRemove(key);
    else safeSet(key, id);
  }, [key]);

  const refresh = useCallback(() =>
    getSpaces()
      .then((found) => {
        setSpaces(found);
        const stored = safeGet(key);
        if (stored !== null && !found.some((space) => space.id === stored)) safeRemove(key);
      })
      .catch((failure: unknown) => {
        if (failure instanceof UnauthorizedError) authErrorRef.current();
      })
      .finally(() => setReady(true)), [key]);

  useEffect(() => {
    const look = () => void refresh();

    look();
    // A space may have been made or deleted in another tab
    window.addEventListener("focus", look);
    return () => window.removeEventListener("focus", look);
  }, [refresh]);

  const active = spaces.some((space) => space.id === chosen) ? chosen : null;
  const value = useMemo(() => ({ spaces, active, setActive, refresh }), [spaces, active, setActive, refresh]);

  if (!ready) {
    return (
      <main className="login-page">
        <p className="app-loading"><span className="app-loading-spinner" aria-hidden="true" />Loading…</p>
      </main>
    );
  }

  return <SpaceContext.Provider value={value}>{children}</SpaceContext.Provider>;
}
