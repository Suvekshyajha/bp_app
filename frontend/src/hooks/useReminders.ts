import { useEffect, useRef, useState } from "react";
import { getReminders } from "../api";
import { nextLook, onRemindersChange, type Reminders } from "../services/reminders";
import { useLoad, type Load } from "./useLoad";

const MAX_LOOKS = 3; // for one due time: a server that does not come round must not be asked for ever

// The user's reminders, read again when something says they changed, when the page is looked at again, and when the
// next one is due.
export function useReminders(onLogout: () => void): Load<Reminders> {
  const [version, setVersion] = useState(0);
  const load = useLoad("reminders", getReminders, onLogout, version);
  const looked = useRef({ at: "", times: 0 });

  useEffect(() => {
    const again = () => setVersion((now) => now + 1);
    const onVisible = () => {
      if (document.visibilityState === "visible") again();
    };
    const stop = onRemindersChange(again);

    window.addEventListener("focus", again);
    document.addEventListener("visibilitychange", onVisible);

    return () => {
      stop();
      window.removeEventListener("focus", again);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, []);

  const all = load.status === "ready" ? load.data.reminders : null;

  useEffect(() => {
    if (!all) return;

    const wait = nextLook(all, Date.now());
    const next = all.map((one) => one.next_at ?? "").filter(Boolean).sort()[0] ?? "";

    if (wait === null) return;
    if (looked.current.at !== next) looked.current = { at: next, times: 0 };
    if (looked.current.times >= MAX_LOOKS) return;

    const timer = window.setTimeout(() => {
      looked.current.times += 1;
      setVersion((now) => now + 1);
    }, wait);

    return () => window.clearTimeout(timer);
  }, [all, version]); // the version too: a look that failed gives the same list, and the next look must still come

  return load;
}
