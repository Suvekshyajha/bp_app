import { useState, type MouseEvent, type ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import { LogoIcon, LogoutIcon, MenuIcon, PlusIcon } from "./Icons";
import { Avatar } from "./Avatar";
import { QuickJump } from "./QuickJump";
import { usePageTitle } from "../hooks/usePageTitle";
import { useSideMenu } from "../hooks/useSideMenu";
import { SideLinks } from "./SideLinks";
import { SpaceSwitcher } from "./SpaceSwitcher";
import { ThemeToggle } from "./ThemeToggle";

// The pages whose content belongs to spaces. The others always show everything.
const IN_SPACES = ["library", "journal", "expenses"];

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
  const menu = useSideMenu(open, () => setOpen(false));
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
      <div ref={menu} className={"sidebar-shell " + (open ? "is-open" : "")}>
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
          <SideLinks current={current} onFollow={guard} />
          {IN_SPACES.includes(current) && <SpaceSwitcher />}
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
      <div className="workspace-main" inert={open}>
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
