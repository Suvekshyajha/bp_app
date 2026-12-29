import type { ReactNode } from "react";

// Line icons shared by the whole app. They are decoration only: the button or
// the text next to them carries the meaning.
function Icon({ children }: { children: ReactNode }) {
  return (
    <svg
      className="icon"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.9"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      {children}
    </svg>
  );
}

export const PlusIcon = () => (
  <Icon><path d="M12 5v14M5 12h14" /></Icon>
);

export const CloseIcon = () => (
  <Icon><path d="M6 6l12 12M18 6L6 18" /></Icon>
);

export const ChatIcon = () => (
  <Icon><path d="M21 11.5a8.4 8.4 0 0 1-12.3 7.4L3 21l2.1-5.7A8.4 8.4 0 1 1 21 11.5z" /></Icon>
);

// A chat in the list: two bubbles talking
export const ThreadIcon = () => (
  <Icon>
    <path d="M15 11a5.5 5.5 0 0 1-8 4.9L3.5 17l1.1-3A5.5 5.5 0 1 1 15 11z" />
    <path d="M16.5 9.2a5 5 0 0 1 3 8l.9 2.6-3-1a5 5 0 0 1-6-.8" />
  </Icon>
);

// The InfoMate mark: three linked points, for things remembered and connected
export const LogoIcon = () => (
  <svg className="logo-icon" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true" focusable="false">
    <path d="M12 6.5 6.5 17h11z" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinejoin="round" />
    <circle cx="12" cy="6.5" r="2.8" />
    <circle cx="6.5" cy="17" r="2.8" />
    <circle cx="17.5" cy="17" r="2.8" />
  </svg>
);

export const TrashIcon = () => (
  <Icon><path d="M4 7h16M10 11v6M14 11v6M5.5 7l1 12a2 2 0 0 0 2 1.8h7a2 2 0 0 0 2-1.8l1-12M9 7V5a1.5 1.5 0 0 1 1.5-1.5h3A1.5 1.5 0 0 1 15 5v2" /></Icon>
);

export const LogoutIcon = () => (
  <Icon><path d="M9 21H5.5A1.5 1.5 0 0 1 4 19.5v-15A1.5 1.5 0 0 1 5.5 3H9M16 17l5-5-5-5M21 12H9" /></Icon>
);

export const MenuIcon = () => (
  <Icon><path d="M4 7h16M4 12h16M4 17h16" /></Icon>
);

export const FolderIcon = () => (
  <Icon><path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" /></Icon>
);

export const FileIcon = () => (
  <Icon><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8zM14 3v5h5M9 13h6M9 17h4" /></Icon>
);

export const PaperclipIcon = () => (
  <Icon><path d="m21.4 11.1-8.5 8.5a5.5 5.5 0 0 1-7.8-7.8l8.5-8.5a3.7 3.7 0 0 1 5.2 5.2l-8.5 8.5a1.8 1.8 0 0 1-2.6-2.6l7.8-7.8" /></Icon>
);

export const UploadIcon = () => (
  <Icon><path d="M12 16V4M7 9l5-5 5 5M4 16v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3" /></Icon>
);

export const ArrowUpIcon = () => (
  <Icon><path d="M12 19V5M6 11l6-6 6 6" /></Icon>
);

export const ArrowRightIcon = () => (
  <Icon><path d="M5 12h14M13 6l6 6-6 6" /></Icon>
);

export const ChevronDownIcon = () => (
  <Icon><path d="m6 9 6 6 6-6" /></Icon>
);

export const StopIcon = () => (
  <Icon><rect x="7" y="7" width="10" height="10" rx="2" fill="currentColor" /></Icon>
);

export const InfoIcon = () => (
  <Icon><circle cx="12" cy="12" r="9" /><path d="M12 11v5M12 8h.01" /></Icon>
);

export const EyeIcon = () => (
  <Icon><path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z" /><circle cx="12" cy="12" r="3" /></Icon>
);

export const EyeOffIcon = () => (
  <Icon><path d="M4 4l16 16M9.9 5.2A10.6 10.6 0 0 1 12 5c6.4 0 10 7 10 7a17.6 17.6 0 0 1-3 3.8M6.5 6.7C3.6 8.7 2 12 2 12s3.6 7 10 7a10 10 0 0 0 4.2-.9M9.9 9.9a3 3 0 0 0 4.2 4.2" /></Icon>
);

// A speech bubble in dashes: a chat that does not stay
export const TemporaryIcon = () => (
  <Icon><path strokeDasharray="3.2 3" d="M12 4c5 0 9 3.3 9 7.5S17 19 12 19c-1.1 0-2.2-.2-3.2-.5L4 20l1.3-3.7C3.9 15 3 13.3 3 11.5 3 7.3 7 4 12 4z" /></Icon>
);

export function StudyIcon() {
  return (
    <svg className="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <rect x="3" y="6" width="14" height="12" rx="2" />
      <path d="M7 3h12a2 2 0 0 1 2 2v10" />
      <path d="M7 11h6" />
    </svg>
  );
}

export function JournalIcon() {
  return (
    <svg className="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M5 4.5A1.5 1.5 0 0 1 6.5 3H19v18H6.5A1.5 1.5 0 0 1 5 19.5z" />
      <path d="M9 8h6M9 12h6" />
    </svg>
  );
}

export function ChartIcon() {
  return (
    <svg className="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M5 20V11M12 20V5M19 20v-6" />
    </svg>
  );
}

export const QualityIcon = () => (
  <Icon>
    <path d="M12 4v16M8 20h8M5 7h14M5 7l-3 7h6zM19 7l-3 7h6z" />
  </Icon>
);

export const PulseIcon = () => (
  <Icon>
    <path d="M3 12h4l3-7 4 14 3-7h4" />
  </Icon>
);

export function WalletIcon() {
  return (
    <svg className="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M4 7.5A2.5 2.5 0 0 1 6.5 5H18a1 1 0 0 1 1 1v2" />
      <path d="M4 7.5V17a2 2 0 0 0 2 2h12a1 1 0 0 0 1-1v-9a1 1 0 0 0-1-1H6.5A2.5 2.5 0 0 1 4 7.5z" />
      <path d="M15.5 13.5h.01" />
    </svg>
  );
}

export const UsersIcon = () => (
  <Icon>
    <circle cx="9" cy="8" r="3.2" />
    <path d="M3 19c0-3.2 2.7-5.2 6-5.2s6 2 6 5.2" />
    <path d="M16 5.2a3 3 0 0 1 0 5.6M18 14.2c1.9.6 3 2.2 3 4.8" />
  </Icon>
);

export function SearchIcon() {
  return (
    <Icon>
      <circle cx="11" cy="11" r="7" />
      <path d="m20 20-3.5-3.5" />
    </Icon>
  );
}

export function GlobeIcon() {
  return (
    <svg className="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <circle cx="12" cy="12" r="9" />
      <path d="M3 12h18M12 3c2.5 2.600 3.800 5.600 3.800 9S14.500 18.400 12 21c-2.500-2.600-3.800-5.600-3.800-9S9.500 5.600 12 3z" />
    </svg>
  );
}

export const MailIcon = () => (
  <Icon><rect x="3" y="5" width="18" height="14" rx="2.5" /><path d="M3.5 7.5l8.5 6 8.5-6" /></Icon>
);

export const LockIcon = () => (
  <Icon><rect x="5" y="11" width="14" height="9" rx="2.5" /><path d="M8 11V8a4 4 0 018 0v3" /></Icon>
);

export const CheckIcon = () => (
  <Icon><path d="M5 12.5l4.5 4.5L19 7.5" /></Icon>
);

export const AlertIcon = () => (
  <Icon><path d="M12 4l9 15.5H3L12 4z" /><path d="M12 10v4M12 17h.01" /></Icon>
);

export const DumbbellIcon = () => (
  <Icon><path d="M6.5 6.5v11M17.5 6.5v11M3.5 9v6M20.5 9v6M6.5 12h11" /></Icon>
);

export const PencilIcon = () => (
  <Icon><path d="M4 20l1-4.2L16.3 4.5a1.8 1.8 0 0 1 2.6 0l.6.6a1.8 1.8 0 0 1 0 2.6L8.2 19 4 20zM14.5 6.5l3 3" /></Icon>
);

export const SmileIcon = () => (
  <Icon><circle cx="12" cy="12" r="8.5" /><path d="M8.5 14a4.2 4.2 0 0 0 7 0M9 9.5h.01M15 9.5h.01" /></Icon>
);

export const DropIcon = () => (
  <Icon><path d="M12 3.5s6 6.2 6 10.5a6 6 0 0 1-12 0c0-4.3 6-10.5 6-10.5z" /></Icon>
);

export const BellIcon = () => (
  <Icon><path d="M6 16.5V11a6 6 0 0 1 12 0v5.5l1.5 2h-15zM10 21h4" /></Icon>
);

export const MoonIcon = () => (
  <Icon><path d="M20 14.2A8.2 8.2 0 0 1 9.8 4a8.2 8.2 0 1 0 10.2 10.2z" /></Icon>
);

export const BookIcon = () => (
  <Icon><path d="M12 6.5C10 5 7 4.7 3.5 5v13.5c3.5-.3 6.5 0 8.5 1.5 2-1.5 5-1.8 8.5-1.5V5C17 4.7 14 5 12 6.5zM12 6.5V20" /></Icon>
);
export const ShieldIcon = () => (
  <Icon><path d="M12 3 5 6v5c0 4.6 3 8 7 10 4-2 7-5.4 7-10V6zM9 12l2 2 4-4" /></Icon>
);
// Widens the strip of pages
export const WidenIcon = () => (
  <Icon><path d="m6 7 5 5-5 5M13 7l5 5-5 5" /></Icon>
);
// Hides or shows the column of chats
export const ColumnIcon = () => (
  <Icon><path d="M5 4h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2zM9.5 4v16" /></Icon>
);
