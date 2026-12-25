import { useEffect, useState } from "react";
import { getHealth } from "../api";

// True while the server cannot be reached. A failed look is repeated until one succeeds.
export function useHealth(): boolean {
  const [apiError, setApiError] = useState(false);

  useEffect(() => {
    let active = true;
    let again = 0;

    const check = () => {
      getHealth()
        .then(() => {
          if (active) setApiError(false);
        })
        .catch(() => {
          if (!active) return;

          setApiError(true);
          again = window.setTimeout(check, 10_000);
        });
    };

    check();

    return () => {
      active = false;
      window.clearTimeout(again);
    };
  }, []);

  return apiError;
}
