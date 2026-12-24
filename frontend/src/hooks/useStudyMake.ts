import { useRef, useState } from "react";
import { UnauthorizedError } from "../api";
import { useSignedOut } from "../components/study/signedOut";

// Something the model makes from the ticked documents on request (a quiz, a guide). One request at a time; what
// was made before stays until the new one is there.
export function useStudyMake<T>(failed: string) {
  const [made, setMade] = useState<T | null>(null);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState("");
  const busy = useRef(false);
  const signedOut = useSignedOut();

  const make = async (work: () => Promise<T>) => {
    if (busy.current) return;
    busy.current = true;
    setRunning(true);
    setError("");

    try {
      setMade(await work());
    } catch (e) {
      if (e instanceof UnauthorizedError) signedOut();
      setError(e instanceof Error && e.message ? e.message : failed);
    } finally {
      busy.current = false;
      setRunning(false);
    }
  };

  return { made, setMade, running, error, make };
}
