import { Suspense, lazy, useEffect, useState, type ReactElement } from "react";
import { BrowserRouter, Navigate, Outlet, Route, Routes, useLocation } from "react-router-dom";
import type { Identity } from "./types";
import {
  clearIdentity,
  getIdentity,
  setIdentity as saveIdentity,
} from "./services/identity";
import { removeKeysOf } from "./services/storage";
import { UnauthorizedError, getMe, logoutRequest } from "./api";
import { SpaceProvider } from "./components/SpaceProvider";
import { ConfirmDialog } from "./components/ConfirmDialog";
import { useKeepAlive } from "./hooks/useKeepAlive";
import { clearJournalDraft } from "./services/journalDraft";
import { LoginPage } from "./pages/LoginPage";

// Each page is its own file, fetched when it is first opened
const LOAD = {
  Chat: () => import("./pages/ChatPage").then((page) => ({ default: page.ChatPage })),
  Insights: () => import("./pages/InsightsPage").then((page) => ({ default: page.InsightsPage })),
  Temporary: () => import("./pages/TemporaryChatPage").then((page) => ({ default: page.TemporaryChatPage })),
  Library: () => import("./pages/LibraryPage").then((page) => ({ default: page.LibraryPage })),
  Journal: () => import("./pages/JournalPage").then((page) => ({ default: page.JournalPage })),
  Study: () => import("./pages/StudyPage").then((page) => ({ default: page.StudyPage })),
  Expense: () => import("./pages/ExpensePage").then((page) => ({ default: page.ExpensePage })),
  System: () => import("./pages/SystemPage").then((page) => ({ default: page.SystemPage })),
  Quality: () => import("./pages/QualityPage").then((page) => ({ default: page.QualityPage })),
  Usage: () => import("./pages/UsagePage").then((page) => ({ default: page.UsagePage })),
  ForgotPassword: () => import("./pages/ForgotPasswordPage").then((page) => ({ default: page.ForgotPasswordPage })),
  ResetPassword: () => import("./pages/ResetPasswordPage").then((page) => ({ default: page.ResetPasswordPage })),
  VerifyEmail: () => import("./pages/VerifyEmailPage").then((page) => ({ default: page.VerifyEmailPage })),
  Account: () => import("./pages/AccountPage").then((page) => ({ default: page.AccountPage })),
};
const ChatPage = lazy(LOAD.Chat);
const InsightsPage = lazy(LOAD.Insights);
const TemporaryChatPage = lazy(LOAD.Temporary);
const LibraryPage = lazy(LOAD.Library);
const JournalPage = lazy(LOAD.Journal);
const StudyPage = lazy(LOAD.Study);
const ExpensePage = lazy(LOAD.Expense);
const SystemPage = lazy(LOAD.System);
const QualityPage = lazy(LOAD.Quality);
const UsagePage = lazy(LOAD.Usage);
const ForgotPasswordPage = lazy(LOAD.ForgotPassword);
const ResetPasswordPage = lazy(LOAD.ResetPassword);
const VerifyEmailPage = lazy(LOAD.VerifyEmail);
const AccountPage = lazy(LOAD.Account);

const Loading = () => (
  <main className="login-page">
    <p className="app-loading">
      <span className="app-loading-spinner" aria-hidden="true" />
      Loading…
    </p>
  </main>
);

// Not signed in: the login page, which remembers the page asked for
function ToLogin() {
  const { pathname, search } = useLocation();

  return <Navigate to="/login" replace state={{ from: pathname + search }} />;
}

// Signed in: on to the page asked for before the login, else the chat
function AfterLogin({ forced }: { forced: boolean }) {
  const from: unknown = (useLocation().state as { from?: unknown } | null)?.from;
  const own = typeof from === "string" && /^\/(?![/\\])/.test(from); // a page of this app, never another site

  return <Navigate to={forced ? "/account" : own ? from : "/chat"} replace />;
}

export default function App() {
  const [identity, setIdentity] = useState<Identity | null>(getIdentity);
  const [goodbye, setGoodbye] = useState(""); // shown on the login page after an account was deleted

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
          emailUnverified: me.email_unverified === true,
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

  const accountDeleted = () => {
    if (identity) removeKeysOf(identity.userId);
    setGoodbye("Your account is deleted. You can make a new one at any time.");
    logOut();
  };

  useKeepAlive(identity !== null && !checking, logOut);

  // The other pages are fetched once this one has settled, so going to them does not wait
  const inside = identity !== null && !checking;

  useEffect(() => {
    if (!inside) return;

    const timer = window.setTimeout(() => {
      for (const load of [LOAD.Chat, LOAD.Library, LOAD.Journal, LOAD.Expense, LOAD.Study, LOAD.Insights]) load().catch(() => undefined);
    }, 2500);

    return () => window.clearTimeout(timer);
  }, [inside]);

  if (checking) return <Loading />;

  // Not signed in: the login page. Signed in after an administrator's reset: only the password page
  // (the server refuses everything else too). Otherwise the page asked for.
  const gate = (page: (me: Identity) => ReactElement) =>
    !identity ? <ToLogin /> : identity.mustChangePassword ? <Navigate to="/account" replace /> : page(identity);

  const passwordChanged = () => {
    if (!identity) return;

    // What is stored may be newer: the reminder to confirm the address writes there
    const updated: Identity = { ...identity, ...getIdentity(), mustChangePassword: false };
    saveIdentity(updated);
    setIdentity(updated);
  };

  return (
    <BrowserRouter>
      <Suspense fallback={<Loading />}>
      <Routes>
        {["/login", "/signup"].map((path) => <Route key={path} path={path} element={identity ? <AfterLogin forced={identity.mustChangePassword === true} /> : <LoginPage notice={goodbye} onAuthenticated={(me) => { setGoodbye(""); setIdentity(me); }} />} />)}
        {/* No login needed: these are for someone who cannot log in */}
        <Route path="/forgot-password" element={<ForgotPasswordPage />} />
        <Route path="/reset-password" element={<ResetPasswordPage />} />
        <Route path="/verify-email" element={<VerifyEmailPage />} />
        {/* One provider around these pages, so going from one to another keeps the active space */}
        <Route
          element={
            identity && !identity.mustChangePassword
              ? <SpaceProvider key={identity.userId} userId={identity.userId} onAuthError={logOut}><Outlet /></SpaceProvider>
              : <Outlet />
          }
        >
        <Route path="/chat/:chatId?" element={gate((me) => <ChatPage identity={me} onLogout={logOut} />)} />
        <Route path="/temporary" element={gate((me) => <TemporaryChatPage displayName={me.displayName} onLogout={logOut} />)} />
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
                onDeleted={accountDeleted}
              />
            ) : (
              <ToLogin />
            )
          }
        />
        {/* Only an administrator has these pages; the server answers 404 to anyone else as well */}
        <Route path="/system" element={gate((me) => (me.isAdmin ? <SystemPage displayName={me.displayName} onLogout={logOut} /> : <Navigate to="/chat" replace />))} />
        <Route path="/quality" element={gate((me) => (me.isAdmin ? <QualityPage displayName={me.displayName} onLogout={logOut} /> : <Navigate to="/chat" replace />))} />
        <Route path="/usage" element={gate((me) => (me.isAdmin ? <UsagePage displayName={me.displayName} onLogout={logOut} /> : <Navigate to="/chat" replace />))} />
        <Route path="*" element={<Navigate to={identity ? (identity.mustChangePassword ? "/account" : "/chat") : "/login"} replace />} />
      </Routes>
      </Suspense>
      <ConfirmDialog />
    </BrowserRouter>
  );
}