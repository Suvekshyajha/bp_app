import { useState, type MouseEvent, type ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ChartIcon, ChatIcon, FileIcon, JournalIcon, StudyIcon, LogoIcon, LogoutIcon, MenuIcon, PlusIcon, PulseIcon, UsersIcon, WalletIcon } from "./Icons";
import { getIdentity } from "../services/identity";
import { Avatar } from "./Avatar";
import { QuickJump } from "./QuickJump";
import { usePageTitle } from "../hooks/usePageTitle";
import { SpaceSwitcher } from "./SpaceSwitcher";
import { ThemeToggle } from "./ThemeToggle";

// The pages whose content belongs to spaces. The others always show everything.
const IN_SPACES = ["library", "journal", "expenses"];

const LINKS = [
  { id: "chat", to: "/chat", label: "Back to chat", icon: <ChatIcon /> },
  { id: "library", to: "/library", label: "Library", icon: <FileIcon /> },
  { id: "journal", to: "/journal", label: "Journal", icon: <JournalIcon /> },
  { id: "expenses", to: "/expenses", label: "Tracker", icon: <WalletIcon /> },
  { id: "study", to: "/study", label: "Study", icon: <StudyIcon /> },
  { id: "insights", to: "/insights", label: "Insights", icon: <ChartIcon /> },
] as const;

// Shown only to an administrator (the server refuses anyone else on its own)
const ADMIN_LINKS = [
  { id: "usage", to: "/usage", label: "Usage", icon: <UsersIcon /> },
  { id: "system", to: "/system", label: "System", icon: <PulseIcon /> },
] as const;

// The frame of the pages beside the chat: sidebar, top bar and, on a phone,
// the same sliding menu the chat page uses.
export function WorkspaceShell({
  current,
  title,
  displayName,
  onLogout,
  canLeave = () => true,
  children,
}: {
  current: "library" | "journal" | "expenses" | "study" | "insights" | "account" | "usage" | "system";
  title: string;
  displayName: string;
  onLogout: () => void;
  canLeave?: () => boolean; // false keeps the user here (unsaved writing)
  children: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const navigate = useNavigate();
  usePageTitle(title);

  const guard = (event: MouseEvent, target: string) => {
    if (target !== current && !canLeave()) event.preventDefault();
    else setOpen(false);
  };

  return (
    <div className="chat-app workspace">
      <button
        type="button"
        className={"mobile-scrim " + (open ? "is-visible" : "")}
        aria-label="Close menu"
        onClick={() => setOpen(false)}
        tabIndex={open ? 0 : -1}
      />
      <div className={"sidebar-shell " + (open ? "is-open" : "")}>
        <aside className="sidebar" aria-label="Workspace">
          <div className="sidebar-brand"><div className="brand-mark"><LogoIcon /></div><span className="brand-name">Info<strong>Mate</strong></span></div>
          <button
            type="button"
            className="new-chat-button"
            onClick={() => {
              if (canLeave()) navigate("/chat", { state: { newChat: true } });
            }}
          >
            <PlusIcon /> New chat
          </button>
          <QuickJump canLeave={canLeave} onDone={() => setOpen(false)} />
          {IN_SPACES.includes(current) && <SpaceSwitcher />}
          <nav className="workspace-nav" aria-label="Sections">
            {(getIdentity()?.isAdmin ? [...LINKS, ...ADMIN_LINKS] : LINKS).map((link) => (
              <Link
                key={link.id}
                to={link.to}
                className={"workspace-link" + (link.id === current ? " is-active" : "")}
                aria-current={link.id === current ? "page" : undefined}
                onClick={(event) => guard(event, link.id)}
              >
                {link.icon} {link.label}
              </Link>
            ))}
          </nav>
          <div className="sidebar-bottom">
            <div className="account-row">
              <Avatar name={displayName} />
              <Link
                to="/account"
                className="account-copy account-link"
                aria-label="Account settings"
                aria-current={current === "account" ? "page" : undefined}
                onClick={(event) => guard(event, "account")}
              >
                <strong>{displayName}</strong><span>Account settings</span>
              </Link>
              <button
                type="button"
                className="logout-button"
                onClick={() => {
                  if (canLeave()) onLogout();
                }}
                aria-label="Log out"
                title="Log out"
              ><LogoutIcon /></button>
            </div>
          </div>
        </aside>
      </div>
      <div className="workspace-main">
        <header className="workspace-topbar">
          <button type="button" className="mobile-menu-button" aria-label="Open menu" onClick={() => setOpen(true)}>
            <MenuIcon />
          </button>
          <p className="workspace-crumb">Workspace <span aria-hidden="true">/</span> <strong>{title}</strong></p>
          <ThemeToggle />
        </header>
        {children}
      </div>
    </div>
  );
}
