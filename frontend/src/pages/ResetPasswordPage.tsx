import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { resetPassword } from "../api";
import { AuthBadge, AuthLayout } from "../components/AuthLayout";
import { AlertIcon, ArrowRightIcon, CheckIcon, EyeIcon, EyeOffIcon, LockIcon } from "../components/Icons";
import { clearIdentity } from "../services/identity";
import { checkNewPassword, MIN_PASSWORD_CHARS } from "../services/passwordCheck";
import { readResetToken } from "../services/resetLink";

// Where the link in the e-mail lands (/reset-password#token=...). The secret is read once from the part
// after the #, which the browser never sends anywhere, and is then taken out of the address bar.
export function ResetPasswordPage() {
  const [token] = useState(() => readResetToken(window.location.hash));
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [shown, setShown] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [done, setDone] = useState("");
  const busy = useRef(false);

  // Out of the address bar and the history, so it is not in a screenshot or a copied address
  useEffect(() => {
    if (token && window.location.hash) window.history.replaceState(null, "", window.location.pathname);
  }, [token]);

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();

    if (busy.current) return;

    const problem = checkNewPassword("", next, confirm);

    if (problem) {
      setError(problem);
      return;
    }

    busy.current = true;
    setSaving(true);
    setError("");

    try {
      setDone(await resetPassword(token, next));
      setNext("");
      setConfirm("");
      clearIdentity(); // every session of the account ended on the server
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "The password could not be changed.");
    } finally {
      busy.current = false;
      setSaving(false);
    }
  };

  const type = shown ? "text" : "password";
  const rules = [
    { text: `At least ${MIN_PASSWORD_CHARS} characters`, met: next.length >= MIN_PASSWORD_CHARS },
    { text: "Both passwords match", met: next.length > 0 && next === confirm },
  ];

  return (
    <AuthLayout step={done ? 4 : token ? 3 : 2}>
      {done ? (
        <div className="auth-panel">
          <AuthBadge tone="success"><CheckIcon /></AuthBadge>
          <h1 id="reset-title">All set</h1>
          <p className="login-description" role="status">{done}</p>
          <Link to="/login" className="primary-button">Log in <ArrowRightIcon /></Link>
        </div>
      ) : !token ? (
        <div className="auth-panel">
          <AuthBadge tone="warning"><AlertIcon /></AuthBadge>
          <h1 id="reset-title">This link can't be used</h1>
          <p className="error-message" role="alert">
            This page needs the link from your e-mail. Open that link again, or ask for a new one.
          </p>
          <Link to="/forgot-password" className="primary-button">Send me a new link <ArrowRightIcon /></Link>
        </div>
      ) : (
        <div className="auth-panel">
          <AuthBadge><LockIcon /></AuthBadge>
          <div className="login-intro">
            <h1 id="reset-title">Choose a new password</h1>
            <p className="login-description">
              Pick one you do not use anywhere else. Every device that is signed in to your account will be signed out.
            </p>
          </div>

          <form onSubmit={submit} className="login-form" noValidate>
            <div className="form-field">
              <label htmlFor="reset-new">New password</label>
              <input
                id="reset-new"
                type={type}
                autoComplete="new-password"
                value={next}
                onChange={(event) => setNext(event.target.value)}
                aria-describedby="reset-rules"
                disabled={saving}
              />
            </div>

            <div className="form-field">
              <label htmlFor="reset-confirm">Repeat the new password</label>
              <input
                id="reset-confirm"
                type={type}
                autoComplete="new-password"
                value={confirm}
                onChange={(event) => setConfirm(event.target.value)}
                aria-describedby="reset-rules"
                disabled={saving}
              />
            </div>

            <ul className="auth-rules" id="reset-rules" aria-label="Password requirements">
              {rules.map((rule) => (
                <li key={rule.text} className={rule.met ? "is-met" : undefined}>
                  <span className="auth-rule-mark" aria-hidden="true">{rule.met && <CheckIcon />}</span>
                  {rule.text}
                  <span className="sr-only">{rule.met ? " (done)" : " (not yet)"}</span>
                </li>
              ))}
            </ul>

            <button type="button" className="account-show" aria-pressed={shown} onClick={() => setShown((value) => !value)}>
              {shown ? <EyeOffIcon /> : <EyeIcon />} {shown ? "Hide passwords" : "Show passwords"}
            </button>

            {error && (
              <p className="error-message" role="alert">
                {error} {/bad|expired|valid/i.test(error) && <Link to="/forgot-password">Ask for a new link</Link>}
              </p>
            )}

            <button type="submit" className="primary-button" aria-busy={saving} disabled={saving || !next || !confirm}>
              {saving ? "Saving…" : "Change password"}
              {saving ? <span className="button-spinner" aria-hidden="true" /> : <ArrowRightIcon />}
            </button>
          </form>
        </div>
      )}

      {!done && <p className="privacy-footnote"><Link to="/login">Back to log in</Link></p>}
    </AuthLayout>
  );
}
