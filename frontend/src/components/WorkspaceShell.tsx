import { useState, type MouseEvent, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { MenuIcon } from "./Icons";
import { NewChatRow } from "./NewChatRow";
import { ReminderBell } from "./ReminderBell";
import { usePageTitle } from "../hooks/usePageTitle";
import { whenYes } from "../services/confirm";
import { useSideMenu } from "../hooks/useSideMenu";
import { SideRail } from "./SideRail";
import { SpaceSwitcher } from "./SpaceSwitcher";
import { ThemeToggle } from "./ThemeToggle";
import { VerifyBanner } from "./VerifyBanner";

// The pages whose content belongs to spaces. The others always show everything.
const IN_SPACES = ["library", "journal", "expenses"];

// The frame of the pages beside the chat: strip of pages, top bar and, on a phone,
// the same sliding menu the chat page uses.
export function WorkspaceShell({
  current,
  title,
  displayName,
  onLogout,
  canLeave = () => true,
  children,
}: {
  current: "library" | "journal" | "expenses" | "study" | "insights" | "account" | "usage" | "system" | "quality" | "temporary";
  title: string;
  displayName: string;
  onLogout: () => void;
  canLeave?: () => boolean | Promise<boolean>; // false keeps the user here (unsaved writing)
  children: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const menu = useSideMenu(open, () => setOpen(false));
  const navigate = useNavigate();
  usePageTitle(title);

  const guard = (event: MouseEvent, target: string) => {
    if (target === current) {
      setOpen(false);
      return;
    }
    if (event.ctrlKey || event.metaKey || event.shiftKey) return; // opens beside this page, which stays as it is

    const answer = canLeave();

    if (answer === true) {
      setOpen(false);
      return;
    }

    // Asked first: the link waits for the answer
    event.preventDefault();
    const to = event.currentTarget.getAttribute("href");

    whenYes(answer, () => {
      setOpen(false);
      if (to) navigate(to);
    });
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
        <SideRail current={current} displayName={displayName} canLeave={canLeave} onFollow={guard} onDone={() => setOpen(false)} onLogout={() => whenYes(canLeave(), onLogout)}>
          <NewChatRow current={current} onFollow={guard} onNew={() => whenYes(canLeave(), () => navigate("/chat", { state: { newChat: true } }))} />
        </SideRail>
      </div>
      <div className="workspace-main" inert={open}>
        <header className="workspace-topbar">
          <button type="button" className="mobile-menu-button" aria-label="Open menu" onClick={() => setOpen(true)}>
            <MenuIcon />
          </button>
          <p className="workspace-crumb"><span>Workspace <span aria-hidden="true">/</span> </span><strong>{title}</strong></p>
          {IN_SPACES.includes(current) && <SpaceSwitcher />}
          <ReminderBell onLogout={onLogout} />
          <ThemeToggle />
        </header>
        <VerifyBanner />
        {children}
      </div>
    </div>
  );
}
