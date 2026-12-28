import { useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { UnauthorizedError, changePassword } from "../api";
import { AccountDevices } from "../components/AccountDevices";
import { DeleteAccount } from "../components/DeleteAccount";
import { DownloadData } from "../components/DownloadData";
import { Avatar } from "../components/Avatar";
import { CheckIcon, EyeIcon, EyeOffIcon, LockIcon, LogoutIcon } from "../components/Icons";
import { PageHead } from "../components/PageHead";
import { WorkspaceShell } from "../components/WorkspaceShell";
import { getEmail } from "../services/identity";
import { MIN_PASSWORD_CHARS, changedMessage, checkNewPassword } from "../services/passwordCheck";

// Who is signed in, and where the user changes their password. It is a page with its own address (/account), so the
// browser's Back and Forward buttons work here like on every other page.
export function AccountPage({
  onLogout,
  displayName = "",
  forced = false,
  onChanged,
  onDeleted = onLogout,
}: {
  onLogout: () => void;
  displayName?: string;
  forced?: boolean; // an administrator reset the password: this is the only page that works until it is changed
  onChanged?: () => void;
  onDeleted?: () => void;
}) {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [shown, setShown] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [changed, setChanged] = useState(0); // how often the password was changed here: it signs the other devices out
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
      setChanged((count) => count + 1);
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
  const email = getEmail();
  const rules = [
    { text: `At least ${MIN_PASSWORD_CHARS} characters`, met: next.length >= MIN_PASSWORD_CHARS },
    { text: "Different from your current password", met: next.length > 0 && current.length > 0 && next !== current },
    { text: "Both new passwords match", met: next.length > 0 && next === confirm },
  ];

  return (
    <WorkspaceShell current="account" title="Account" displayName={displayName} onLogout={onLogout}>
      <main className="library-page journal-page account-page">
        <div className="journal-inner">
          <PageHead title="Account settings" text="Your details, your password and where you are signed in." />

          {forced && (
            <p className="account-forced" role="status">
              An administrator reset your password. Choose a new one to continue. Use the temporary password
              you were given as the current password.
            </p>
          )}

          <div className="account-columns">
            <section className="account-card account-profile" aria-labelledby="account-profile-title">
              <h2 id="account-profile-title" className="sr-only">Your details</h2>
              <Avatar name={displayName} />
              <div>
                <strong>{displayName}</strong>
                {email && <span>{email}</span>}
              </div>
              <button type="button" className="account-logout" onClick={onLogout}><LogoutIcon /> Log out of this browser</button>
            </section>

            <form className="account-card" onSubmit={submit} aria-labelledby="account-form-title" noValidate>
              <div className="account-title">
                <span className="account-badge" aria-hidden="true"><LockIcon /></span>
                <div>
                  <h2 id="account-form-title">Change password</h2>
                  <p>Changing it signs you out on every other device. This browser stays signed in.</p>
                </div>
              </div>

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
              {!forced && <p className="account-forgot"><Link to="/forgot-password">Forgot your current password?</Link></p>}

              <div className="account-pair">
                <div className="form-field">
                  <label htmlFor="new-password">New password</label>
                  <input
                    id="new-password"
                    type={type}
                    autoComplete="new-password"
                    value={next}
                    onChange={(event) => setNext(event.target.value)}
                    aria-describedby="password-rules"
                    disabled={saving}
                  />
                </div>
                <div className="form-field">
                  <label htmlFor="confirm-password">Repeat the new password</label>
                  <input
                    id="confirm-password"
                    type={type}
                    autoComplete="new-password"
                    value={confirm}
                    onChange={(event) => setConfirm(event.target.value)}
                    aria-describedby="password-rules"
                    disabled={saving}
                  />
                </div>
              </div>

              <ul className="auth-rules" id="password-rules" aria-label="Password requirements">
                {rules.map((rule) => (
                  <li key={rule.text} className={rule.met ? "is-met" : undefined}>
                    <span className="auth-rule-mark" aria-hidden="true">{rule.met && <CheckIcon />}</span>
                    {rule.text}
                    <span className="sr-only">{rule.met ? " (done)" : " (not yet)"}</span>
                  </li>
                ))}
              </ul>
              <p className="account-tip">Tip: a few random words are easier to remember and harder to guess than one short word.</p>

              {/* announced when it appears, so a screen reader hears the result */}
              <div aria-live="polite">
                {error && <p className="error-message" role="alert">{error}</p>}
                {notice && <p className="account-success" role="status"><CheckIcon />{notice}</p>}
              </div>

              <div className="account-actions">
                <button type="submit" className="primary-button account-save" aria-busy={saving} disabled={saving || !current || !next || !confirm}>
                  {saving ? "Saving…" : "Change password"}
                  {saving && <span className="button-spinner" aria-hidden="true" />}
                </button>
                <button type="button" className="account-show" aria-pressed={shown} onClick={() => setShown((value) => !value)}>
                  {shown ? <EyeOffIcon /> : <EyeIcon />} {shown ? "Hide passwords" : "Show passwords"}
                </button>
              </div>
            </form>
          </div>

          {!forced && <AccountDevices version={changed} onLogout={onLogout} />}
          {!forced && (
            <div className="account-columns account-security">
              <DownloadData onLogout={onLogout} />
              <DeleteAccount onLogout={onLogout} onDeleted={onDeleted} />
            </div>
          )}
        </div>
      </main>
    </WorkspaceShell>
  );
}
