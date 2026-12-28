import type { MouseEvent, ReactNode } from "react";
import { Link } from "react-router-dom";
import { getIdentity } from "../services/identity";
import { ChartIcon, ChatIcon, FileIcon, JournalIcon, PulseIcon, QualityIcon, StudyIcon, TemporaryIcon, UsersIcon, WalletIcon } from "./Icons";

const LINKS: { id: string; to: string; label: string; icon: ReactNode; admin?: true }[] = [
  { id: "chat", to: "/chat", label: "Chat", icon: <ChatIcon /> },
  { id: "temporary", to: "/temporary", label: "Temporary chat", icon: <TemporaryIcon /> },
  { id: "library", to: "/library", label: "Library", icon: <FileIcon /> },
  { id: "journal", to: "/journal", label: "Journal", icon: <JournalIcon /> },
  { id: "expenses", to: "/expenses", label: "Tracker", icon: <WalletIcon /> },
  { id: "study", to: "/study", label: "Study", icon: <StudyIcon /> },
  { id: "insights", to: "/insights", label: "Insights", icon: <ChartIcon /> },
  // Shown only to an administrator (the server refuses anyone else on its own)
  { id: "usage", to: "/usage", label: "Usage", icon: <UsersIcon />, admin: true },
  { id: "system", to: "/system", label: "System", icon: <PulseIcon />, admin: true },
  { id: "quality", to: "/quality", label: "Quality", icon: <QualityIcon />, admin: true },
];

// The links to every page, the same in every sidebar. `compact` puts them in two columns, to leave room for the chats.
export function SideLinks({ current, compact = false, disabled = false, onFollow }: {
  current: string;
  compact?: boolean;
  disabled?: boolean; // an answer is being written: leaving now would cut it off
  onFollow?: (event: MouseEvent, id: string) => void;
}) {
  const links = LINKS.filter((link) => !link.admin || getIdentity()?.isAdmin);

  return (
    <nav className={"workspace-nav" + (compact ? " is-compact" : "")} aria-label="Sections">
      {links.map((link) =>
        disabled && link.id !== current ? (
          <button key={link.id} type="button" className="workspace-link" disabled title="Wait for the answer to finish">
            {link.icon} {link.label}
          </button>
        ) : (
          <Link
            key={link.id}
            to={link.to}
            className={"workspace-link" + (link.id === current ? " is-active" : "")}
            aria-current={link.id === current ? "page" : undefined}
            onClick={(event) => onFollow?.(event, link.id)}
          >
            {link.icon} {link.label}
          </Link>
        ),
      )}
    </nav>
  );
}
