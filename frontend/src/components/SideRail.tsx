import type { MouseEvent, ReactNode } from "react";
import { Link } from "react-router-dom";
import { useWideMenu } from "../hooks/useMenuLayout";
import { getIdentity } from "../services/identity";
import { Avatar } from "./Avatar";
import { LockIcon, LogoIcon, LogoutIcon, ShieldIcon, WidenIcon } from "./Icons";
import { QuickJump } from "./QuickJump";
import { RailMenu } from "./RailMenu";
import { SideLinks } from "./SideLinks";
import { ADMIN, CHAT, YOURS } from "./pageLinks";

// The strip of pages on the left of every page. It can be widened to full names, and on a phone it is the top and
// the bottom of the sliding menu, with `children` (the chats) between them.
export function SideRail({ current, displayName, waiting = false, locked = false, canLeave, onFollow, onNewChat, onDone, onLogout, children }: {
  current: string;
  displayName: string;
  waiting?: boolean; // an answer is being written: leaving now would cut it off
  locked?: boolean;
  canLeave?: () => boolean | Promise<boolean>;
  onFollow?: (event: MouseEvent, id: string) => void;
  onNewChat?: () => void; // on the chat page itself
  onDone?: () => void; // a place was chosen (closes the menu on a phone)
  onLogout: () => void;
  children?: ReactNode;
}) {
  const { roomy, wide, setWide } = useWideMenu();
  const isAdmin = getIdentity()?.isAdmin === true;
  const inAdmin = ADMIN.some((link) => link.id === current);
  const links = { current, disabled: waiting, onFollow };

  return (
    <div className={"side-rail" + (wide ? " is-wide" : "")}>
      <div className="rail-top">
        <div className="sidebar-brand"><div className="brand-mark"><LogoIcon /></div><span className="brand-name">Info<strong>Mate</strong></span></div>
        <QuickJump disabled={locked || waiting} canLeave={canLeave} onNewChat={onNewChat} onDone={onDone} />
      </div>
      <nav className="workspace-nav" aria-label="Sections">
        <SideLinks links={CHAT} {...links} />
        {wide && <p className="rail-heading">Yours</p>}
        <SideLinks links={YOURS} {...links} />
        {wide && isAdmin && <><p className="rail-heading">Admin</p><SideLinks links={ADMIN} {...links} /></>}
      </nav>
      {children}
      <div className="rail-foot">
        {isAdmin && !wide && (
          <RailMenu label="Admin" className={inAdmin ? "is-active" : ""} name={<><ShieldIcon /> <span>Admin</span></>}>
            <SideLinks links={ADMIN} {...links} />
          </RailMenu>
        )}
        {roomy && (
          <button type="button" className="workspace-link rail-widen" aria-expanded={wide} aria-label={wide ? "Collapse the menu" : "Expand the menu"} onClick={() => setWide(!wide)}>
            <WidenIcon /> <span>{wide ? "Collapse" : "Expand"}</span>
          </button>
        )}
        <RailMenu
          label={`${displayName}, account and log out`}
          className={"rail-account" + (current === "account" ? " is-active" : "")}
          name={<><Avatar name={displayName} /><span className="rail-person"><strong>{displayName}</strong><small>Account and log out</small></span></>}
        >
          {locked || waiting ? (
            <button type="button" className="workspace-link" disabled title="Wait for the answer to finish"><LockIcon /> <span>Account settings</span></button>
          ) : (
            <Link to="/account" className="workspace-link" aria-current={current === "account" ? "page" : undefined} onClick={(event) => onFollow?.(event, "account")}>
              <LockIcon /> <span>Account settings</span>
            </Link>
          )}
          <button type="button" className="workspace-link" onClick={onLogout} disabled={locked}><LogoutIcon /> <span>Log out</span></button>
        </RailMenu>
      </div>
    </div>
  );
}
