import { useEffect, useState } from "react";
import { getMe, resendVerification } from "../api";
import { getIdentity, setIdentity } from "../services/identity";

// Shown on every page until the email address is confirmed, because until then the server refuses whatever asks the
// AI. The link is often opened on another device or tab, so it looks again when the person comes back to this one.
export function VerifyBanner() {
  const [waiting, setWaiting] = useState(() => getIdentity()?.emailUnverified === true);
  const [email] = useState(() => getIdentity()?.email ?? "");
  const [sending, setSending] = useState(false);
  const [note, setNote] = useState("");

  useEffect(() => {
    if (!waiting) return;

    let left = false;

    const look = () => {
      getMe().then(
        (me) => {
          if (left || me.email_unverified === true) return;

          const known = getIdentity();
          if (known?.userId === me.user_id) setIdentity({ ...known, emailUnverified: false });
          setWaiting(false);
        },
        () => undefined, // looked at again next time
      );
    };

    look();
    window.addEventListener("focus", look);

    return () => {
      left = true;
      window.removeEventListener("focus", look);
    };
  }, [waiting]);

  if (!waiting) return null;

  const send = async () => {
    setSending(true);

    try {
      setNote(await resendVerification());
    } catch (failure) {
      setNote(failure instanceof Error ? failure.message : "The mail could not be sent.");
    } finally {
      setSending(false);
    }
  };

  return (
    <section className="verify-banner" aria-label="Confirm your email address">
      <p>
        <strong>Confirm your email address.</strong> We sent a link to {email}. Until you open it you can look around,
        but chat answers, uploads, study tools and saving to the journal are off.
      </p>
      <button type="button" onClick={() => void send()} disabled={sending}>{sending ? "Sending…" : "Send a new link"}</button>
      <p className="verify-note" role="status">{note}</p>
    </section>
  );
}
