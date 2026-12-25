import { useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { forgotPassword } from "../api";
import { getIdentity } from "../services/identity";
import { AuthBadge, AuthLayout } from "../components/AuthLayout";
import { ArrowRightIcon, MailIcon } from "../components/Icons";

// Asks for an email with a link to choose a new password. It says the same thing whether or not the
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
    <AuthLayout step={answer ? 2 : 1}>
      {answer ? (
        <div className="auth-panel">
          <AuthBadge tone="success"><MailIcon /></AuthBadge>
          <h1 id="forgot-title">Check your email</h1>
          <p className="login-description" role="status">{answer}</p>
          <p className="field-hint auth-tip">
            Nothing arrived? Look in your spam folder, or wait a few minutes and ask again.
          </p>
          <button type="button" className="auth-secondary" onClick={() => setAnswer("")}>
            Use a different address
          </button>
        </div>
      ) : (
        <div className="auth-panel">
          <AuthBadge><MailIcon /></AuthBadge>
          <div className="login-intro">
            <h1 id="forgot-title">Forgot your password?</h1>
            <p className="login-description">
              Type the email address of your account. If it has one, we send a link to choose a new password.
            </p>
          </div>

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
              {sending ? <span className="button-spinner" aria-hidden="true" /> : <ArrowRightIcon />}
            </button>
          </form>
        </div>
      )}

      <p className="privacy-footnote">{getIdentity() ? <Link to="/account">Back to account settings</Link> : <Link to="/login">Back to log in</Link>}</p>
    </AuthLayout>
  );
}
