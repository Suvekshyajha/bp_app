import { useEffect, useRef } from "react";
import { UnauthorizedError, getMe } from "../api";

// The server ends a login after some idle minutes (SESSION_MINUTES, 12). It
// only hears about requests, so reading or typing has to be reported to it.
export const KEEP_ALIVE_MS = 2 * 60 * 1000;

const ACTIVITY = ["pointerdown", "pointermove", "keydown", "scroll", "touchstart"] as const;

export function useKeepAlive(loggedIn: boolean, onEnded: () => void) {
  const ended = useRef(onEnded);

  useEffect(() => {
    ended.current = onEnded;
  }, [onEnded]);

  useEffect(() => {
    if (!loggedIn) return;

    let last = Date.now();

    const active = () => {
      if (Date.now() - last < KEEP_ALIVE_MS) return;
      last = Date.now();

      getMe().catch((error: unknown) => {
        // Anything else (server unreachable) is left to the next try
        if (error instanceof UnauthorizedError) ended.current();
      });
    };

    // capture: scrolling happens inside the message list, which does not bubble
    const options = { capture: true, passive: true };
    ACTIVITY.forEach((name) => window.addEventListener(name, active, options));

    return () => ACTIVITY.forEach((name) => window.removeEventListener(name, active, options));
  }, [loggedIn]);
}
