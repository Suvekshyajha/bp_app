import { useRef, useState, type FormEvent } from "react";
import { UnauthorizedError, deleteAccount } from "../api";

const WORD = "DELETE";

// The one thing here that cannot be taken back, so it asks for the password and a typed word.
export function DeleteAccount({ onLogout, onDeleted }: { onLogout: () => void; onDeleted: () => void }) {
  const [password, setPassword] = useState("");
  const [word, setWord] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const sending = useRef(false);
  const ready = password !== "" && word.trim() === WORD;

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();

    if (sending.current || !ready) return;

    sending.current = true;
    setBusy(true);
    setError("");

    try {
      await deleteAccount(password);
      onDeleted();
    } catch (failure) {
      if (failure instanceof UnauthorizedError) {
        onLogout();
        return;
      }
      setError(failure instanceof Error ? failure.message : "The account could not be deleted.");
    } finally {
      sending.current = false;
      setBusy(false);
    }
  };

  return (
    <form className="account-card" onSubmit={submit} aria-labelledby="account-delete-title" noValidate>
      <div className="account-title">
        <div>
          <h2 id="account-delete-title">Delete my account</h2>
          <p>
            This deletes your account and everything in it, for good: chats, remembered facts, journal, tracker, study
            cards and documents. Nobody can bring it back. Download your data first if you want to keep it.
          </p>
          <p>
            You are logged out at once, and the last copies are removed about 15 minutes later. A backup made
            before today keeps its copy until that backup is deleted.
          </p>
        </div>
      </div>
      <div className="form-field">
        <label htmlFor="delete-password">Password of this account</label>
        <input
          id="delete-password"
          type="password"
          autoComplete="current-password"
          value={password}
          onChange={(event) => setPassword(event.target.value)}
          disabled={busy}
        />
      </div>
      <div className="form-field">
        <label htmlFor="delete-word">Type {WORD} to confirm</label>
        <input
          id="delete-word"
          type="text"
          autoComplete="off"
          autoCapitalize="characters"
          spellCheck={false}
          value={word}
          onChange={(event) => setWord(event.target.value)}
          disabled={busy}
        />
      </div>
      <div aria-live="polite">{error && <p className="error-message" role="alert">{error}</p>}</div>
      <div className="account-actions">
        <button type="submit" className="primary-button is-danger account-save" aria-busy={busy} disabled={busy || !ready}>
          {busy ? "Deleting…" : "Delete my account"}
          {busy && <span className="button-spinner" aria-hidden="true" />}
        </button>
      </div>
    </form>
  );
}
