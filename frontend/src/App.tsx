import { useEffect, useState } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import type { Identity } from "./types";
import {
  clearIdentity,
  getIdentity,
  setIdentity as saveIdentity,
} from "./services/identity";
import { UnauthorizedError, getMe, logoutRequest } from "./api";
import { useKeepAlive } from "./hooks/useKeepAlive";
import { clearJournalDraft } from "./services/journalDraft";
import { LoginPage } from "./pages/LoginPage";
import { ChatPage } from "./pages/ChatPage";
import { LibraryPage } from "./pages/LibraryPage";
import { JournalPage } from "./pages/JournalPage";
import { ExpensePage } from "./pages/ExpensePage";
import { AccountPage } from "./pages/AccountPage";

export default function App() {
  const [identity, setIdentity] = useState<Identity | null>(getIdentity);

  // If we think we are logged in, ask the server to confirm the session.
  const [checking, setChecking] = useState(() => getIdentity() !== null);

  useEffect(() => {
    if (!checking) return;

    let active = true;

    getMe()
      .then((me) => {
        if (!active) return;

        const confirmed: Identity = {
          userId: me.user_id,
          displayName: me.username,
          email: me.email,
        };

        saveIdentity(confirmed);
        setIdentity(confirmed);
      })
      .catch((error: unknown) => {
        // Session ended or expired: go to the login page.
        // Other errors (API down) keep the screen and show the API banner.
        if (error instanceof UnauthorizedError) {
          clearIdentity();
          if (active) setIdentity(null);
        }
      })
      .finally(() => {
        if (active) setChecking(false);
      });

    return () => {
      active = false;
    };
    // Runs once when the app opens.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const logOut = () => {
    clearJournalDraft(); // writing kept on this device is not left behind for the next person
    clearIdentity();
    setIdentity(null);
    // Also end the session on the server (best effort)
    void logoutRequest().catch(() => undefined);
  };

  useKeepAlive(identity !== null && !checking, logOut);

  if (checking) {
    return (
      <main className="login-page">
        <p className="app-loading">
          <span className="app-loading-spinner" aria-hidden="true" />
          Loading…
        </p>
      </main>
    );
  }

  return (
    <BrowserRouter>
      <Routes>
        <Route path="/login" element={identity ? <Navigate to="/chat" replace /> : <LoginPage onAuthenticated={setIdentity} />} />
        <Route path="/chat" element={identity ? <ChatPage identity={identity} onLogout={logOut} /> : <Navigate to="/login" replace />} />
        <Route path="/library" element={identity ? <LibraryPage displayName={identity.displayName} onLogout={logOut} /> : <Navigate to="/login" replace />} />
        <Route path="/journal" element={identity ? <JournalPage displayName={identity.displayName} onLogout={logOut} /> : <Navigate to="/login" replace />} />
        <Route path="/expenses" element={identity ? <ExpensePage displayName={identity.displayName} onLogout={logOut} /> : <Navigate to="/login" replace />} />
        <Route path="/account" element={identity ? <AccountPage displayName={identity.displayName} onLogout={logOut} /> : <Navigate to="/login" replace />} />
        <Route path="*" element={<Navigate to={identity ? "/chat" : "/login"} replace />} />
      </Routes>
    </BrowserRouter>
  );
}