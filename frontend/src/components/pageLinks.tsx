import type { ReactNode } from "react";
import { ChartIcon, ChatIcon, FileIcon, JournalIcon, PulseIcon, QualityIcon, StudyIcon, UsersIcon, WalletIcon } from "./Icons";

// The pages of the side menu, by group
export interface PageLink { id: string; to: string; label: string; icon: ReactNode }

export const CHAT: PageLink[] = [{ id: "chat", to: "/chat", label: "Chat", icon: <ChatIcon /> }];

export const YOURS: PageLink[] = [
  { id: "library", to: "/library", label: "Library", icon: <FileIcon /> },
  { id: "journal", to: "/journal", label: "Journal", icon: <JournalIcon /> },
  { id: "expenses", to: "/expenses", label: "Tracker", icon: <WalletIcon /> },
  { id: "study", to: "/study", label: "Study", icon: <StudyIcon /> },
  { id: "insights", to: "/insights", label: "Insights", icon: <ChartIcon /> },
];

// Shown only to an administrator (the server refuses anyone else on its own)
export const ADMIN: PageLink[] = [
  { id: "usage", to: "/usage", label: "Usage", icon: <UsersIcon /> },
  { id: "system", to: "/system", label: "System", icon: <PulseIcon /> },
  { id: "quality", to: "/quality", label: "Quality", icon: <QualityIcon /> },
];
