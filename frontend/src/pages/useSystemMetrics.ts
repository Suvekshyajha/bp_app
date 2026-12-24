import { useCallback, useEffect, useRef, useState } from "react";
import { NotFoundError, UnauthorizedError, getSystemMetrics } from "../api";
import { sampleOf, type Sample, type ServiceAnswer } from "../services/systemMetrics";

const EVERY_MS = 5000;
const KEEP_MS = 11 * 60 * 1000; // a little more than the activity chart shows

export interface SystemMetrics {
  answers: ServiceAnswer[] | null; // the last ones that arrived
  samples: Sample[];
  at: number; // when they arrived
  status: "loading" | "live" | "lost" | "denied";
}

// Asks for the numbers every few seconds while the page is in view. A failed look keeps the last numbers.
export function useSystemMetrics(onLogout: () => void): SystemMetrics {
  const [state, setState] = useState<SystemMetrics>({ answers: null, samples: [], at: 0, status: "loading" });
  const asking = useRef(false);

  const look = useCallback(async () => {
    if (asking.current || document.hidden) return;
    asking.current = true;

    try {
      const answers = await getSystemMetrics();
      const at = Date.now();

      setState((last) => ({
        answers, at, status: "live", samples: [...last.samples.filter((one) => one.at > at - KEEP_MS), sampleOf(answers, at)],
      }));
    } catch (failure) {
      if (failure instanceof UnauthorizedError) onLogout();
      else setState((last) => ({ ...last, status: failure instanceof NotFoundError ? "denied" : "lost" }));
    } finally {
      asking.current = false;
    }
  }, [onLogout]);

  const denied = state.status === "denied";

  useEffect(() => {
    if (denied) return;

    const first = setTimeout(look, 0);
    const timer = setInterval(look, EVERY_MS);

    document.addEventListener("visibilitychange", look);

    return () => {
      clearTimeout(first);
      clearInterval(timer);
      document.removeEventListener("visibilitychange", look);
    };
  }, [look, denied]);

  return state;
}
