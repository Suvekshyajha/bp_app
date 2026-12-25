import { useEffect, useRef, useState } from "react";
import { UnauthorizedError } from "../api";

export type Load<T> = { status: "loading" } | { status: "error" } | { status: "ready"; data: T };

const LOADING: Load<never> = { status: "loading" };
export const FAILED: Load<never> = { status: "error" };

// Runs `load` again whenever `key` changes (a null key waits). An answer for an older key is dropped, so a slow
// reply for the month before can never replace the month shown now. A new `version` reads the same thing again: what is
// shown stays until the answer is there, and stays when that fails.
export function useLoad<T>(key: string | null, load: () => Promise<T>, onLogout: () => void, version: string | number = 0): Load<T> {
  const [state, setState] = useState<{ key: string | null; result: Load<T> }>({ key: null, result: LOADING });
  const latest = useRef({ load, onLogout });

  useEffect(() => {
    latest.current = { load, onLogout };
  });

  useEffect(() => {
    if (key === null) return;

    let current = true;

    latest.current.load().then(
      (data) => {
        if (current) setState({ key, result: { status: "ready", data } });
      },
      (failure: unknown) => {
        if (!current) return;
        if (failure instanceof UnauthorizedError) latest.current.onLogout();
        setState((shown) => (shown.key === key && shown.result.status === "ready" ? shown : { key, result: FAILED }));
      },
    );

    return () => {
      current = false;
    };
  }, [key, version]);

  return state.key === key && key !== null ? state.result : LOADING;
}
