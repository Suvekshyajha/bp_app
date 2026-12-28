import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { verifyEmail } from "../api";
import { AuthBadge, AuthLayout } from "../components/AuthLayout";
import { AlertIcon, ArrowRightIcon, CheckIcon } from "../components/Icons";
import { readResetToken } from "../services/resetLink";

const STEPS = ["Create your account", "Open the email", "Confirm the address"];

// Where the link in the "confirm your address" mail lands (/verify-email#token=...). It is spent by the button, never
// by opening the page, so a mail program that opens every link to check it does not use it up.
export function VerifyEmailPage() {
  const [token] = useState(() => readResetToken(window.location.hash));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [done, setDone] = useState("");
  const busy = useRef(false);

  // Out of the address bar and the history, as on the reset page
  useEffect(() => {
    if (token && window.location.hash) window.history.replaceState(null, "", window.location.pathname);
  }, [token]);

  const confirm = async () => {
    if (busy.current) return;

    busy.current = true;
    setSaving(true);
    setError("");

    try {
      setDone(await verifyEmail(token));
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "The address could not be confirmed.");
    } finally {
      busy.current = false;
      setSaving(false);
    }
  };

  return (
    <AuthLayout
      step={done ? 4 : 3}
      steps={STEPS}
      label="Steps to a confirmed address"
      title="One last step."
      copy="Confirming your address shows that the account is yours, and lets us reach you if you forget your password."
    >
      <div className="auth-panel">
        <AuthBadge tone={done ? "success" : token ? "primary" : "warning"}>{token ? <CheckIcon /> : <AlertIcon />}</AuthBadge>
        <h1>{done ? "All set" : token ? "Confirm your email address" : "This link can't be used"}</h1>

        {done ? (
          <>
            <p className="login-description" role="status">{done}</p>
            <Link to="/chat" className="primary-button">Continue <ArrowRightIcon /></Link>
          </>
        ) : token ? (
          <>
            <p className="login-description">Press the button to confirm that this address is yours.</p>
            {error && <p className="error-message" role="alert">{error}</p>}
            <button type="button" className="primary-button" aria-busy={saving} disabled={saving} onClick={() => void confirm()}>
              {saving ? "Confirming…" : "Confirm my address"}
            </button>
          </>
        ) : (
          <p className="error-message" role="alert">
            This page needs the link from your email. Open that link again, or log in and ask for a new one.
          </p>
        )}
      </div>

      {!done && <p className="privacy-footnote"><Link to="/login">Go to log in</Link></p>}
    </AuthLayout>
  );
}
