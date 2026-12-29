import { useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import type { Identity } from "../types";
import { readInvite } from "../services/inviteLink";
import { setIdentity } from "../services/identity";
import { API_BASE_URL } from "../config";
import {
  ArrowRightIcon,
  ChatIcon,
  LogoIcon,
  EyeIcon,
  EyeOffIcon,
  FileIcon,
} from "../components/Icons";
import { ThemeToggle } from "../components/ThemeToggle";

export function LoginPage({
  onAuthenticated,
  notice = "",
}: {
  notice?: string; // what just happened, such as an account that was deleted
  onAuthenticated: (identity: Identity) => void;
}) {
  // A personal invite link (/signup#invite=...&email=...) opens the sign-up form, filled in
  const [invited] = useState(() => readInvite(window.location.hash));
  const [isSignup, setIsSignup] = useState(Boolean(invited.code));
  const [displayName, setDisplayName] = useState("");
  const [email, setEmail] = useState(invited.email);
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [inviteCode, setInviteCode] = useState(invited.code);
  // Whether signup needs an invite code. "optional": the server could not be asked
  const [invite, setInvite] = useState<"hidden" | "optional" | "required">("hidden");

  // Out of the address bar and the history, so it is not in a screenshot or a copied address
  useEffect(() => {
    if (invited.code && window.location.hash) window.history.replaceState(null, "", window.location.pathname);
  }, [invited]);

  useEffect(() => {
    let left = false;

    fetch(`${API_BASE_URL}/api/signup-options`)
      .then(async (response) => {
        if (!response.ok) throw new Error();
        return (await response.json()) as { invite_required?: boolean };
      })
      .then(
        (options) => { if (!left) setInvite(options.invite_required === true ? "required" : "hidden"); },
        () => { if (!left) setInvite("optional"); },
      );

    return () => { left = true; };
  }, []);

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError("");

    const name = displayName.trim();
    const enteredEmail = email.trim().toLowerCase();

    if (isSignup && !name) return;

    setLoading(true);

    try {
      const response = await fetch(
        `${API_BASE_URL}/api/${isSignup ? "signup" : "login"}`,
        {
          method: "POST",
          credentials: "include", // lets the server set the session cookie
          headers: {
            "Content-Type": "application/json",
            Accept: "application/json",
          },
          body: JSON.stringify(
            isSignup
              ? {
                  username: name,
                  email: enteredEmail,
                  password,
                  ...(inviteCode.trim() ? { invite_code: inviteCode.trim() } : {}),
                }
              : { email: enteredEmail, password },
          ),
        },
      );

      const data = await response.json();

      if (!response.ok) {
        throw new Error(data.detail || "Authentication failed.");
      }

      const identity: Identity = {
        userId: data.user_id,
        displayName: data.username,
        email: enteredEmail,
        isAdmin: data.is_admin === true,
        mustChangePassword: data.must_change_password === true,
        emailUnverified: data.email_unverified === true,
      };

      if (!identity.userId) {
        throw new Error("The server returned an invalid authentication response.");
      }

      const saved = setIdentity(identity);

      if (!saved) {
        throw new Error("Could not save your login. Check browser storage.");
      }

      onAuthenticated(identity);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Something went wrong. Please try again.",
      );
    } finally {
      setLoading(false);
    }
  };

  return (
    <main className="login-page">
      <ThemeToggle className="theme-toggle--corner" />
      <aside className="login-aside">
        <div className="login-brand">
          <div className="brand-mark brand-mark--large" aria-hidden="true"><LogoIcon /></div>
          <span className="brand-name">
            Info<strong>Mate</strong>
          </span>
        </div>

        <div className="login-context">
          <p className="login-context-title">
            Your conversations, with context.
          </p>
          <p className="login-context-copy">
            Come back to earlier chats and documents without starting over.
          </p>

          {/* Pictures only: nothing here can be used */}
          <div className="login-preview" aria-hidden="true">
            <div className="preview-card preview-card--chat">
              <span className="preview-label"><ChatIcon /> Ask</span>
              <span className="preview-text">What did we plan for the trip?</span>
              <span className="preview-line preview-line--short" />
              <span className="preview-reply">Pokhara, in May</span>
            </div>
            <div className="preview-card preview-card--document">
              <span className="preview-label"><FileIcon /> notes.pdf</span>
              <span className="preview-line" />
              <span className="preview-line preview-line--medium" />
              <span className="preview-line preview-line--short" />
            </div>
            <div className="preview-card preview-card--recent">
              <span className="preview-label"><ChatIcon /> Remembered</span>
              <span className="preview-text">Prefers short answers</span>
              <span className="preview-line preview-line--medium" />
            </div>
          </div>
        </div>

        <p className="login-context-footer">
          A private place for your conversations and files.
        </p>
      </aside>

      <div className="login-main">
        <section className="login-card" aria-labelledby="login-title">
          {/* The key replays the short fade when switching log in / sign up */}
          <div className="login-intro" key={isSignup ? "signup" : "login"}>
            <h1 id="login-title">
              {isSignup
                ? "Create your account."
                : "Welcome back to your thinking space."}
            </h1>

            <p className="login-description">
              {isSignup
                ? "Create an account to start chatting and save your conversation history."
                : "Log in to continue your conversations."}
            </p>
          </div>

          <form onSubmit={handleSubmit} className="login-form">
            {isSignup && (
              <div className="form-field form-field--enter">
                <label htmlFor="display-name">Your name</label>
                <input
                  id="display-name"
                  type="text"
                  autoComplete="name"
                  maxLength={48}
                  value={displayName}
                  onChange={(event) => setDisplayName(event.target.value)}
                  placeholder="Your name"
                  required
                />
              </div>
            )}

            <div className="form-field">
              <label htmlFor="email">Email address</label>
              <input
                id="email"
                type="email"
                autoComplete="email"
                maxLength={254}
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                placeholder="you@example.com"
                required
              />
            </div>

            <div className="form-field">
              <label htmlFor="password">Password</label>
              <div className="password-field">
                <input
                  id="password"
                  type={showPassword ? "text" : "password"}
                  autoComplete={isSignup ? "new-password" : "current-password"}
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  placeholder="Enter your password"
                  minLength={8}
                  aria-describedby={isSignup ? "password-hint" : undefined}
                  required
                />
                <button
                  type="button"
                  className="password-toggle"
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  title={showPassword ? "Hide password" : "Show password"}
                  onClick={() => setShowPassword((shown) => !shown)}
                >
                  {showPassword ? <EyeOffIcon /> : <EyeIcon />}
                </button>
              </div>
              {isSignup && (
                <p className="field-hint" id="password-hint">
                  Use at least 8 characters.
                </p>
              )}
            </div>

            {isSignup && invite !== "hidden" && (
              <div className="form-field">
                <label htmlFor="invite-code">
                  {invite === "required" ? "Invite code" : "Invite code (if you have one)"}
                </label>
                <input
                  id="invite-code"
                  type="text"
                  autoComplete="off"
                  maxLength={200}
                  value={inviteCode}
                  onChange={(event) => setInviteCode(event.target.value)}
                  required={invite === "required"}
                  aria-describedby={invited.code ? "invite-hint" : undefined}
                />
                {invited.code && <p className="field-hint" id="invite-hint">Your invite is filled in. Use the email address it was made for.</p>}
              </div>
            )}

            {isSignup && (
              <div className="signup-privacy">
                <strong>Before you sign up</strong>
                <ul>
                  <li>Your chats and documents are stored encrypted.</li>
                  <li>Their text is sent to outside AI services (such as Groq and Google) to create replies.</li>
                  <li>The AI may recall earlier chats in new ones. You can make it forget, or delete a chat.</li>
                  <li>Nobody monitors chats. In an emergency, contact local emergency services.</li>
                </ul>
              </div>
            )}

            {notice && !error && <p className="account-success" role="status">{notice}</p>}
            {error && (
              <p className="error-message" role="alert">
                {error}
              </p>
            )}

            <button
              type="submit"
              className="primary-button"
              aria-busy={loading}
              disabled={
                loading ||
                !email.trim() ||
                !password ||
                (isSignup && !displayName.trim()) ||
                (isSignup && invite === "required" && !inviteCode.trim())
              }
            >
              {loading
                ? "Please wait..."
                : isSignup
                  ? "Create account"
                  : "Log in"}
              {loading ? (
                <span className="button-spinner" aria-hidden="true" />
              ) : (
                <ArrowRightIcon />
              )}
            </button>
          </form>

          {!isSignup && (
            <p className="login-forgot">
              <Link to="/forgot-password">Forgot your password?</Link>
            </p>
          )}

          <p className="privacy-footnote">
            {isSignup ? "Already have an account? " : "Don't have an account? "}
            <button
              type="button"
              onClick={() => {
                setIsSignup(!isSignup);
                setShowPassword(false);
                setError("");
              }}
            >
              {isSignup ? "Log in" : "Sign up"}
            </button>
          </p>
        </section>
      </div>
    </main>
  );
}