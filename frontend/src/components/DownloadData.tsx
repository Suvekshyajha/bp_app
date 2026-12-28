import { useRef, useState, type FormEvent } from "react";
import { UnauthorizedError, downloadMyData } from "../api";
import { downloadZip } from "../services/journalExport";
import { localToday } from "../services/localDay";

// Everything the user has here, as one file. The password is asked for again, because an open browser alone is not enough.
export function DownloadData({ onLogout }: { onLogout: () => void }) {
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [done, setDone] = useState(false);
  const sending = useRef(false); // a second click must not use up the second download of the day

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();

    if (sending.current) return;

    sending.current = true;
    setBusy(true);
    setError("");
    setDone(false);

    try {
      downloadZip(`infomate-data-${localToday()}.zip`, await downloadMyData(password));
      setPassword("");
      setDone(true);
    } catch (failure) {
      if (failure instanceof UnauthorizedError) {
        onLogout();
        return;
      }
      setError(failure instanceof Error ? failure.message : "Your data could not be downloaded.");
    } finally {
      sending.current = false;
      setBusy(false);
    }
  };

  return (
    <div className="account-columns account-data">
      <form className="account-card" onSubmit={submit} aria-labelledby="account-data-title" noValidate>
        <div className="account-title">
          <div>
            <h2 id="account-data-title">Download my data</h2>
            <p>
              One ZIP file with your chats, remembered facts, journal, tracker, study cards and documents.
              Anyone who has the file can read it, so keep it somewhere safe.
            </p>
          </div>
        </div>
        <div className="form-field">
          <label htmlFor="download-password">Your password</label>
          <input
            id="download-password"
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            disabled={busy}
          />
        </div>
        <div aria-live="polite">
          {error && <p className="error-message" role="alert">{error}</p>}
          {done && <p className="account-tip" role="status">Your file is ready. If it holds a file called MISSING.txt, some data could not be read.</p>}
        </div>
        <div className="account-actions">
          <button type="submit" className="primary-button account-save" aria-busy={busy} disabled={busy || !password}>
            {busy ? "Preparing your file…" : "Download my data"}
            {busy && <span className="button-spinner" aria-hidden="true" />}
          </button>
        </div>
      </form>
    </div>
  );
}
