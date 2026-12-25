import { useEffect, useState, type ReactElement } from "react";
import { BrowserRouter, Navigate, Outlet, Route, Routes } from "react-router-dom";
import type { Identity } from "./types";
import {
  clearIdentity,
  getIdentity,
  setIdentity as saveIdentity,
} from "./services/identity";
import { UnauthorizedError, getMe, logoutRequest } from "./api";
import { SpaceProvider } from "./components/SpaceProvider";
import { useKeepAlive } from "./hooks/useKeepAlive";
import { clearJournalDraft } from "./services/journalDraft";
import { LoginPage } from "./pages/LoginPage";
import { ChatPage } from "./pages/ChatPage";
import { InsightsPage } from "./pages/InsightsPage";
import { LibraryPage } from "./pages/LibraryPage";
import { JournalPage } from "./pages/JournalPage";
import { StudyPage } from "./pages/StudyPage";
import { ExpensePage } from "./pages/ExpensePage";
import { SystemPage } from "./pages/SystemPage";
import { UsagePage } from "./pages/UsagePage";
import { ForgotPasswordPage } from "./pages/ForgotPasswordPage";
import { ResetPasswordPage } from "./pages/ResetPasswordPage";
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
          isAdmin: me.is_admin === true,
          mustChangePassword: me.must_change_password === true,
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

  // Not signed in: the login page. Signed in after an administrator's reset: only the password page
  // (the server refuses everything else too). Otherwise the page asked for.
  const gate = (page: (me: Identity) => ReactElement) =>
    !identity ? <Navigate to="/login" replace /> : identity.mustChangePassword ? <Navigate to="/account" replace /> : page(identity);

  const passwordChanged = () => {
    if (!identity) return;

    const updated: Identity = { ...identity, mustChangePassword: false };
    saveIdentity(updated);
    setIdentity(updated);
  };

  return (
    <BrowserRouter>
      <Routes>
        <Route path="/login" element={identity ? <Navigate to={identity.mustChangePassword ? "/account" : "/chat"} replace /> : <LoginPage onAuthenticated={setIdentity} />} />
        {/* No login needed: these are for someone who cannot log in */}
        <Route path="/forgot-password" element={<ForgotPasswordPage />} />
        <Route path="/reset-password" element={<ResetPasswordPage />} />
        {/* One provider around these pages, so going from one to another keeps the active space */}
        <Route
          element={
            identity && !identity.mustChangePassword
              ? <SpaceProvider key={identity.userId} userId={identity.userId} onAuthError={logOut}><Outlet /></SpaceProvider>
              : <Outlet />
          }
        >
        <Route path="/chat" element={gate((me) => <ChatPage identity={me} onLogout={logOut} />)} />
        <Route path="/library" element={gate((me) => <LibraryPage displayName={me.displayName} onLogout={logOut} />)} />
        <Route path="/journal" element={gate((me) => <JournalPage displayName={me.displayName} onLogout={logOut} />)} />
        <Route path="/expenses" element={gate((me) => <ExpensePage displayName={me.displayName} onLogout={logOut} />)} />
        <Route path="/study" element={gate((me) => <StudyPage displayName={me.displayName} onLogout={logOut} />)} />
        <Route path="/insights" element={gate((me) => <InsightsPage displayName={me.displayName} onLogout={logOut} />)} />
        </Route>
        <Route
          path="/account"
          element={
            identity ? (
              <AccountPage
                displayName={identity.displayName}
                onLogout={logOut}
                forced={identity.mustChangePassword === true}
                onChanged={passwordChanged}
              />
            ) : (
              <Navigate to="/login" replace />
            )
          }
        />
        {/* Only an administrator has these pages; the server answers 404 to anyone else as well */}
        <Route path="/system" element={gate((me) => (me.isAdmin ? <SystemPage displayName={me.displayName} onLogout={logOut} /> : <Navigate to="/chat" replace />))} />
        <Route path="/usage" element={gate((me) => (me.isAdmin ? <UsagePage displayName={me.displayName} onLogout={logOut} /> : <Navigate to="/chat" replace />))} />
        <Route path="*" element={<Navigate to={identity ? (identity.mustChangePassword ? "/account" : "/chat") : "/login"} replace />} />
      </Routes>
    </BrowserRouter>
  );
}