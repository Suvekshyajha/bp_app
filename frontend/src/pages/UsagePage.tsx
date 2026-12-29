import { useCallback, useEffect, useRef, useState, type MouseEvent } from "react";
import { NotFoundError, UnauthorizedError, blockUser, getAdminUsers, resetUserPassword, unblockUser } from "../api";
import { InvitePeople } from "../components/InvitePeople";
import { PageHead } from "../components/PageHead";
import { SearchIcon } from "../components/Icons";
import { WorkspaceShell } from "../components/WorkspaceShell";
import { filterUsers, sortUsers, statusText, usageShare, usageText } from "../services/adminText";
import type { AdminUser, AdminUsers } from "../types";

type Action = { kind: "block" | "unblock" | "reset"; user: AdminUser };

const QUESTION: Record<Action["kind"], (user: AdminUser) => string> = {
  block: (user) => `Block ${user.email}? They are signed out at once and cannot log in until you unblock them.`,
  unblock: (user) => `Unblock ${user.email}? They can log in again.`,
  reset: (user) =>
    `Reset the password of ${user.email}? They are signed out, and you get a temporary password to give them. It is shown only once.`,
};

// What an administrator sees of each account: numbers and a status, never a message or a document.
export function UsagePage({ onLogout, displayName = "" }: { onLogout: () => void; displayName?: string }) {
  const [data, setData] = useState<AdminUsers | null>(null);
  const [status, setStatus] = useState<"loading" | "ready" | "error" | "denied">("loading");
  const [query, setQuery] = useState("");
  const opener = useRef<HTMLButtonElement | null>(null);
  const [asking, setAsking] = useState<Action | null>(null);
  const [working, setWorking] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [temporary, setTemporary] = useState<{ email: string; password: string } | null>(null);
  const busy = useRef(false);

  const load = useCallback(() => {
    getAdminUsers()
      .then((loaded) => {
        setData(loaded);
        setStatus("ready");
      })
      .catch((failure: unknown) => {
        if (failure instanceof UnauthorizedError) onLogout();
        else if (failure instanceof NotFoundError) setStatus("denied");
        else setStatus("error");
      });
  }, [onLogout]);

  useEffect(() => {
    load();
  }, [load]);

  const confirm = async () => {
    if (!asking || busy.current) return;

    busy.current = true;
    setWorking(true);
    setError("");
    setNotice("");

    try {
      if (asking.kind === "block") {
        await blockUser(asking.user.id);
        setNotice(`${asking.user.email} is blocked.`);
      } else if (asking.kind === "unblock") {
        await unblockUser(asking.user.id);
        setNotice(`${asking.user.email} can log in again.`);
      } else {
        const password = await resetUserPassword(asking.user.id);
        setTemporary({ email: asking.user.email, password });
      }

      setAsking(null);
      load();
    } catch (failure) {
      if (failure instanceof UnauthorizedError) {
        onLogout();
        return;
      }

      setError(failure instanceof Error ? failure.message : "That did not work.");
    } finally {
      busy.current = false;
      setWorking(false);
    }
  };

  // The question takes the focus (Cancel), and Cancel gives it back
  const open = (event: MouseEvent<HTMLButtonElement>, question: NonNullable<typeof asking>) => {
    opener.current = event.currentTarget;
    setAsking(question);
  };

  const close = () => {
    setAsking(null);
    opener.current?.focus();
  };

  const shown = data ? sortUsers(filterUsers(data.users, query)) : [];

  return (
    <WorkspaceShell current="usage" title="Usage" displayName={displayName} onLogout={onLogout}>
      <main className="library-page journal-page usage-page">
        <div className="journal-inner">
          <PageHead title="Usage" text="Numbers only: no message, document or journal entry is shown here." />

          {status === "loading" && <p className="list-note">Loading accounts…</p>}
          {status === "denied" && <p className="error-message" role="alert">This page is for administrators.</p>}
          {status === "error" && (
            <p className="error-message" role="alert">
              Could not load the accounts.{" "}
              <button type="button" className="load-more-button" onClick={load}>Retry</button>
            </p>
          )}

          {notice && <p className="account-success" role="status">{notice}</p>}
          {error && <p className="error-message" role="alert">{error}</p>}

          {temporary && (
            <section className="usage-temp" aria-label="Temporary password">
              <p>
                Temporary password for <strong>{temporary.email}</strong>. Give it to them now: it is not shown again.
              </p>
              <code className="usage-temp-code">{temporary.password}</code>
              <button type="button" className="load-more-button" onClick={() => setTemporary(null)}>
                I have copied it
              </button>
            </section>
          )}

          {asking && (
            <section key={asking.kind + asking.user.id} className="usage-confirm" role="alertdialog" aria-label="Please confirm">
              <p>{QUESTION[asking.kind](asking.user)}</p>
              <div className="usage-confirm-buttons">
                <button type="button" className={"primary-button" + (asking.kind === "unblock" ? "" : " is-danger")} onClick={confirm} disabled={working} aria-busy={working}>
                  {working ? "Working…" : asking.kind === "block" ? "Block" : asking.kind === "unblock" ? "Unblock" : "Reset password"}
                </button>
                <button type="button" className="load-more-button" autoFocus onClick={close} disabled={working}>
                  Cancel
                </button>
              </div>
            </section>
          )}

          {data && (
            <>
              <InvitePeople onLogout={onLogout} />
              <div className="usage-tools">
                <label htmlFor="usage-search" className="usage-search-label">Find an account</label>
                <div className="lib-search-wrap">
                <SearchIcon />
                <input
                  id="usage-search"
                  className="lib-search"
                  type="search"
                  value={query}
                  onChange={(event) => setQuery(event.target.value)}
                  placeholder="Name or email"
                  maxLength={100}
                />
                </div>
                <p className="field-hint">
                  {shown.length} of {data.total} accounts. Daily limit: {data.dailyLimit} messages each.
                </p>
              </div>

              <table className="usage-table">
                <caption className="sr-only">Accounts and their use today</caption>
                <thead>
                  <tr>
                    <th scope="col">Account</th>
                    <th scope="col">Messages today</th>
                    <th scope="col">Open sessions</th>
                    <th scope="col">Status</th>
                    <th scope="col"><span className="sr-only">Actions</span></th>
                  </tr>
                </thead>
                <tbody>
                  {shown.map((user) => (
                    <tr key={user.id} className={user.isBlocked ? "is-blocked" : undefined}>
                      <td>
                        <strong>{user.username}</strong>
                        <span className="usage-email">{user.email}</span>
                        {user.isAdmin && <span className="usage-badge">Administrator</span>}
                      </td>
                      <td data-label="Messages today">
                        {usageText(user, data.dailyLimit)}
                        <span className="usage-bar" aria-hidden="true">
                          <span style={{ width: Math.round(usageShare(user, data.dailyLimit) * 100) + "%" }} />
                        </span>
                      </td>
                      <td data-label="Open sessions">{user.openSessions}</td>
                      <td data-label="Status">{statusText(user)}</td>
                      <td><div className="usage-actions">
                        {user.isAdmin ? (
                          <span className="field-hint">Not changed here</span>
                        ) : (
                          <>
                            <button
                              type="button"
                              className="load-more-button"
                              aria-label={(user.isBlocked ? "Unblock " : "Block ") + user.email}
                              onClick={(event) => open(event, { kind: user.isBlocked ? "unblock" : "block", user })}
                            >
                              {user.isBlocked ? "Unblock" : "Block"}
                            </button>
                            <button
                              type="button"
                              className="load-more-button"
                              aria-label={"Reset password of " + user.email}
                              onClick={(event) => open(event, { kind: "reset", user })}
                            >
                              Reset password
                            </button>
                          </>
                        )}
                      </div></td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {shown.length === 0 && <p className="list-note">No account matches.</p>}
            </>
          )}
        </div>
      </main>
    </WorkspaceShell>
  );
}
