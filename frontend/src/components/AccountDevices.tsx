import { useState } from "react";
import { UnauthorizedError, endDevice, endOtherDevices, getDevices, getSecurityEvents } from "../api";
import { useLoad } from "../hooks/useLoad";
import type { SecurityEventKind } from "../types";

const EVENT_TEXT: Record<SecurityEventKind, string> = {
  new_device: "Logged in on a new device",
  password_changed: "Password changed",
  password_reset: "Password changed with a link from an email",
  password_reset_by_admin: "Password reset by an administrator",
  device_signed_out: "Logged a device out",
  others_signed_out: "Logged all other devices out",
  email_confirmed: "Email address confirmed",
  data_downloaded: "Data downloaded",
};

const moment = (iso: string) => new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });

// Where the account is signed in, and what happened to it lately. `version` changes when the password does.
export function AccountDevices({ version, onLogout }: { version: number; onLogout: () => void }) {
  const [changes, setChanges] = useState(0);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");
  const read = `${version}/${changes}`;
  const devices = useLoad("devices", getDevices, onLogout, read);
  const events = useLoad("events", getSecurityEvents, onLogout, read);

  const run = async (work: () => Promise<string>) => {
    setBusy(true);
    setNote("");

    try {
      setNote(await work());
    } catch (failure) {
      if (failure instanceof UnauthorizedError) {
        onLogout();
        return;
      }
      setNote("That did not work. The list shows how it is now.");
    } finally {
      setBusy(false);
      setChanges((count) => count + 1); // read again either way
    }
  };

  const others = devices.status === "ready" ? devices.data.filter((device) => !device.current).length : 0;

  return (
    <div className="account-columns account-security">
      <section className="account-card" aria-labelledby="account-devices-title">
        <div className="account-title">
          <div>
            <h2 id="account-devices-title">Signed-in devices</h2>
            <p>If you do not know one of these, log it out and change your password.</p>
          </div>
        </div>

        {devices.status === "loading" && <p className="account-tip">Loading…</p>}
        {devices.status === "error" && <p className="account-tip">The devices could not be loaded. Open this page again to retry.</p>}
        {devices.status === "ready" && (
          <ul className="account-list">
            {devices.data.map((device) => (
              <li key={device.id}>
                <div>
                  <strong>{device.device}</strong>
                  <span>{device.current ? "This device" : `Last used ${moment(device.lastUsed)}`}</span>
                  <span>Logged in {moment(device.signedIn)}</span>
                </div>
                {!device.current && (
                  <button
                    type="button"
                    className="account-small"
                    disabled={busy}
                    aria-label={`Log out ${device.device}, last used ${moment(device.lastUsed)}`}
                    onClick={() => void run(async () => { await endDevice(device.id); return `${device.device} was logged out.`; })}
                  >
                    Log out
                  </button>
                )}
              </li>
            ))}
          </ul>
        )}

        {others > 1 && (
          <button
            type="button"
            className="account-logout"
            disabled={busy}
            onClick={() => void run(async () => { await endOtherDevices(); return "All other devices were logged out."; })}
          >
            Log out all other devices
          </button>
        )}
        <p className="account-tip" aria-live="polite">{note}</p>
      </section>

      <section className="account-card" aria-labelledby="account-events-title">
        <div className="account-title">
          <div>
            <h2 id="account-events-title">Security history</h2>
            <p>The last 90 days.</p>
          </div>
        </div>

        {events.status === "loading" && <p className="account-tip">Loading…</p>}
        {events.status === "error" && <p className="account-tip">The history could not be loaded. Open this page again to retry.</p>}
        {events.status === "ready" && events.data.length === 0 && (
          <p className="account-tip">Nothing yet. Logins on new devices and password changes will be listed here.</p>
        )}
        {events.status === "ready" && events.data.length > 0 && (
          <ul className="account-list account-events" tabIndex={0} aria-labelledby="account-events-title">
            {events.data.map((event) => (
              <li key={event.id}>
                <div>
                  <strong>{EVENT_TEXT[event.kind] ?? "Account changed"}</strong>
                  <span>{event.device ? `${event.device}, ` : ""}{moment(event.at)}</span>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
