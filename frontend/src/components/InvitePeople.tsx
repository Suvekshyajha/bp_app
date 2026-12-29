import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { cancelInvite, createInvite, getInvites, NotFoundError, UnauthorizedError } from "../api";
import { ask } from "../services/confirm";
import type { Invite } from "../types";

const until = (iso: string) => new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short" });

// Personal invites: a link for one address that opens one account. The link is shown once, right after it is made.
export function InvitePeople({ onLogout }: { onLogout: () => void }) {
  const [invites, setInvites] = useState<Invite[]>([]);
  const [email, setEmail] = useState("");
  const [made, setMade] = useState<{ email: string; link: string } | null>(null);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState("");
  const [working, setWorking] = useState(false);
  const busy = useRef(false);

  const failed = useCallback((failure: unknown, text: string) => {
    if (failure instanceof UnauthorizedError) onLogout();
    else setError(failure instanceof NotFoundError || !(failure instanceof Error) ? text : failure.message);
  }, [onLogout]);

  const load = useCallback(
    () => getInvites().then(setInvites, (failure: unknown) => failed(failure, "Could not load the invites.")),
    [failed],
  );

  useEffect(() => {
    void load();
  }, [load]);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const address = email.trim();

    if (!address || busy.current) return;

    busy.current = true;
    setWorking(true);
    setError("");
    setMade(null);
    setCopied(false);

    try {
      setMade(await createInvite(address));
      setEmail("");
      await load();
    } catch (failure) {
      failed(failure, "The invite could not be made.");
    } finally {
      busy.current = false;
      setWorking(false);
    }
  };

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(made!.link);
      setCopied(true);
    } catch {
      setError("The link could not be copied. Select it and copy it yourself.");
    }
  };

  const cancel = async (invite: Invite) => {
    const yes = await ask({ title: `Cancel the invite for ${invite.email}?`, text: "The link stops working.", action: "Cancel invite", danger: true });

    if (!yes) return;

    setError("");
    try {
      await cancelInvite(invite.id);
      if (made?.email === invite.email) setMade(null);
    } catch (failure) {
      failed(failure, "This invite was already used or cancelled.");
    }
    await load();
  };

  return (
    <section className="invite-people" aria-labelledby="invite-title">
      <h2 id="invite-title">Invite someone</h2>
      <p className="field-hint">The link works once, for this address only, for 7 days.</p>
      <form className="invite-form" onSubmit={submit}>
        <label htmlFor="invite-email" className="sr-only">Email address to invite</label>
        <input
          id="invite-email" className="lib-search" type="email" value={email} maxLength={254} required
          placeholder="friend@example.com" autoComplete="off" onChange={(event) => setEmail(event.target.value)}
        />
        <button type="submit" className="primary-button" disabled={working || !email.trim()} aria-busy={working}>
          {working ? "Working…" : "Make invite link"}
        </button>
      </form>

      {error && <p className="error-message" role="alert">{error}</p>}

      {made && (
        <div className="usage-temp" role="status">
          <p>Invite link for <strong>{made.email}</strong>. Send it only to them: it is not shown again.</p>
          <code className="invite-link">{made.link}</code>
          <button type="button" className="load-more-button" onClick={copy}>{copied ? "Copied" : "Copy link"}</button>
        </div>
      )}

      {invites.length > 0 && (
        <ul className="invite-list" aria-label="Invites not used yet">
          {invites.map((invite) => (
            <li key={invite.id}>
              <span>{invite.email}</span>
              <span className="field-hint">Until {until(invite.expiresAt)}</span>
              <button type="button" className="load-more-button" aria-label={"Cancel the invite for " + invite.email} onClick={() => void cancel(invite)}>
                Cancel
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
