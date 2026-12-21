import { useRef, useState, type FormEvent } from "react";
import { UnauthorizedError, changePassword } from "../api";
import { EyeIcon, EyeOffIcon } from "../components/Icons";
import { WorkspaceShell } from "../components/WorkspaceShell";
import { changedMessage, checkNewPassword } from "../services/passwordCheck";

// Where the user changes their password. It is a page with its own address (/account), so the
// browser's Back and Forward buttons work here like on every other page.
export function AccountPage({
  onLogout,
  displayName = "",
  forced = false,
  onChanged,
}: {
  onLogout: () => void;
  displayName?: string;
  forced?: boolean; // an administrator reset the password: this is the only page that works until it is changed
  onChanged?: () => void;
}) {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [shown, setShown] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const sending = useRef(false); // a second click before the first answer must not send twice

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();

    if (sending.current) return;

    setNotice("");
    const problem = checkNewPassword(current, next, confirm);

    if (problem) {
      setError(problem);
      return;
    }

    sending.current = true;
    setSaving(true);
    setError("");

    try {
      const { signedOutDevices } = await changePassword(current, next);

      setCurrent("");
      setNext("");
      setConfirm("");
      setShown(false);
      setNotice(changedMessage(signedOutDevices));
      onChanged?.();
    } catch (failure) {
      if (failure instanceof UnauthorizedError) {
        onLogout();
        return;
      }

      // what was typed stays, so the user can correct it
      setError(failure instanceof Error ? failure.message : "The password could not be changed.");
    } finally {
      sending.current = false;
      setSaving(false);
    }
  };

  const type = shown ? "text" : "password";

  return (
    <WorkspaceShell current="account" title="Account" displayName={displayName} onLogout={onLogout}>
      <main className="library-page journal-page account-page">
        <div className="journal-inner">
          <header className="journal-head">
            <div>
              <span className="journal-kicker">YOUR ACCOUNT</span>
              <h1>Change password</h1>
              <p>
                Choosing a new password signs you out on every other device. This browser stays signed in.
              </p>
              {forced && (
                <p className="account-forced" role="status">
                  An administrator reset your password. Choose a new one to continue. Use the temporary password
                  you were given as the current password.
                </p>
              )}
            </div>
          </header>

          <form className="account-card" onSubmit={submit} aria-labelledby="account-form-title" noValidate>
            <h2 id="account-form-title" className="account-form-title">Password</h2>

            <div className="form-field">
              <label htmlFor="current-password">Current password</label>
              <input
                id="current-password"
                type={type}
                autoComplete="current-password"
                value={current}
                onChange={(event) => setCurrent(event.target.value)}
                disabled={saving}
              />
            </div>

            <div className="form-field">
              <label htmlFor="new-password">New password</label>
              <input
                id="new-password"
                type={type}
                autoComplete="new-password"
                value={next}
                onChange={(event) => setNext(event.target.value)}
                aria-describedby="new-password-hint"
                disabled={saving}
              />
              <p className="field-hint" id="new-password-hint">Use at least 8 characters.</p>
            </div>

            <div className="form-field">
              <label htmlFor="confirm-password">Repeat the new password</label>
              <input
                id="confirm-password"
                type={type}
                autoComplete="new-password"
                value={confirm}
                onChange={(event) => setConfirm(event.target.value)}
                disabled={saving}
              />
            </div>

            <button
              type="button"
              className="account-show"
              aria-pressed={shown}
              onClick={() => setShown((value) => !value)}
            >
              {shown ? <EyeOffIcon /> : <EyeIcon />} {shown ? "Hide passwords" : "Show passwords"}
            </button>

            {/* announced when it appears, so a screen reader hears the result */}
            <div aria-live="polite">
              {error && <p className="error-message" role="alert">{error}</p>}
              {notice && <p className="account-success" role="status">{notice}</p>}
            </div>

            <button
              type="submit"
              className="primary-button account-save"
              aria-busy={saving}
              disabled={saving || !current || !next || !confirm}
            >
              {saving ? "Saving…" : "Change password"}
              {saving && <span className="button-spinner" aria-hidden="true" />}
            </button>
          </form>
        </div>
      </main>
    </WorkspaceShell>
  );
}
