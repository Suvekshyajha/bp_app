import { useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { forgotPassword } from "../api";
import { LogoIcon } from "../components/Icons";
import { ThemeToggle } from "../components/ThemeToggle";

// Asks for an e-mail with a link to choose a new password. It says the same thing whether or not the
// address has an account (the server does too), so it cannot be used to find out who is registered.
export function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [sending, setSending] = useState(false);
  const [answer, setAnswer] = useState("");
  const [error, setError] = useState("");
  const busy = useRef(false); // a second click before the first answer must not send twice

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();

    const wanted = email.trim();
    if (!wanted || busy.current) return;

    busy.current = true;
    setSending(true);
    setError("");

    try {
      setAnswer(await forgotPassword(wanted));
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Something went wrong. Please try again.");
    } finally {
      busy.current = false;
      setSending(false);
    }
  };

  return (
    <main className="login-page">
      <ThemeToggle className="theme-toggle--corner" />
      <div className="login-main">
        <section className="login-card" aria-labelledby="forgot-title">
          <div className="login-brand">
            <div className="brand-mark" aria-hidden="true"><LogoIcon /></div>
            <span className="brand-name">Info<strong>Mate</strong></span>
          </div>

          <div className="login-intro">
            <h1 id="forgot-title">Forgot your password?</h1>
            <p className="login-description">
              Type the e-mail address of your account. If it has one, we send a link to choose a new password.
            </p>
          </div>

          {answer ? (
            <>
              <p className="account-success" role="status">{answer}</p>
              <p className="field-hint">
                Nothing arrived? Look in your spam folder, or wait a few minutes and ask again.
              </p>
            </>
          ) : (
            <form onSubmit={submit} className="login-form">
              <div className="form-field">
                <label htmlFor="forgot-email">Email address</label>
                <input
                  id="forgot-email"
                  type="email"
                  autoComplete="email"
                  maxLength={254}
                  value={email}
                  onChange={(event) => setEmail(event.target.value)}
                  placeholder="you@example.com"
                  disabled={sending}
                  required
                />
              </div>

              {error && <p className="error-message" role="alert">{error}</p>}

              <button type="submit" className="primary-button" aria-busy={sending} disabled={sending || !email.trim()}>
                {sending ? "Sending…" : "Send me a link"}
                {sending && <span className="button-spinner" aria-hidden="true" />}
              </button>
            </form>
          )}

          <p className="privacy-footnote"><Link to="/login">Back to log in</Link></p>
        </section>
      </div>
    </main>
  );
}
