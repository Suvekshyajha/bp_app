import { useEffect, useId, useRef, useState, type KeyboardEvent as Key, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { useNavigate } from "react-router-dom";
import { whenYes } from "../services/confirm";
import { getIdentity } from "../services/identity";
import { ChartIcon, ChatIcon, FileIcon, JournalIcon, LockIcon, PlusIcon, PulseIcon, QualityIcon, SearchIcon, StudyIcon, TemporaryIcon, UsersIcon, WalletIcon } from "./Icons";

interface Place {
  label: string;
  about: string; // what it is for; also searched
  words: string; // other words someone may type for it
  to: string;
  icon: ReactNode;
}

const NEW_CHAT = "new-chat";

const PLACES: Place[] = [
  { label: "New chat", about: "Ask something", words: "start question", to: NEW_CHAT, icon: <PlusIcon /> },
  { label: "Chat", about: "Your conversations", words: "back messages home", to: "/chat", icon: <ChatIcon /> },
  { label: "Temporary chat", about: "A chat that is not saved", words: "private incognito secret", to: "/temporary", icon: <TemporaryIcon /> },
  { label: "Library", about: "Upload and find documents", words: "files pdf notes", to: "/library", icon: <FileIcon /> },
  { label: "Journal", about: "Write about your day, log your mood", words: "diary entry feeling", to: "/journal", icon: <JournalIcon /> },
  { label: "Tracker", about: "Add spending, workouts and habits", words: "expenses money budget list shopping gym water", to: "/expenses", icon: <WalletIcon /> },
  { label: "Study", about: "Flashcards, quizzes and guides", words: "learn exam revise cards", to: "/study", icon: <StudyIcon /> },
  { label: "Insights", about: "Your month in numbers", words: "total spent charts calendar summary", to: "/insights", icon: <ChartIcon /> },
  { label: "Account", about: "Password and settings", words: "profile security", to: "/account", icon: <LockIcon /> },
];

const ADMIN_PLACES: Place[] = [
  { label: "Usage", about: "People and their use", words: "admin users", to: "/usage", icon: <UsersIcon /> },
  { label: "System", about: "How the services are doing", words: "admin metrics status", to: "/system", icon: <PulseIcon /> },
  { label: "Quality", about: "How good the answers are", words: "admin ragas scores judge evaluation", to: "/quality", icon: <QualityIcon /> },
];

// Every typed word has to start a word of the place. Names come before descriptions.
function find(places: Place[], typed: string): Place[] {
  const wanted = typed.toLowerCase().split(/\s+/).filter(Boolean);
  const starts = (text: string, word: string) => text.toLowerCase().split(/[\s,]+/).some((part) => part.startsWith(word));
  const found = places.filter((place) => wanted.every((word) => starts(`${place.label} ${place.about} ${place.words}`, word)));

  return wanted.length === 0 ? found : found.sort((a, b) => Number(starts(b.label, wanted[0])) - Number(starts(a.label, wanted[0])));
}

const onMac = /Mac|iPhone|iPad/.test(navigator.userAgent);

// Ctrl+K (or the button) opens a small search box that goes to any page
export function QuickJump({ disabled = false, canLeave = () => true, onNewChat, onDone }: {
  disabled?: boolean; // leaving now would cut an answer off
  canLeave?: () => boolean | Promise<boolean>; // false keeps the user here (unsaved writing)
  onNewChat?: () => void; // on the chat page itself
  onDone?: () => void; // a place was chosen (closes the menu on a phone)
}) {
  const [open, setOpen] = useState(false);
  const [typed, setTyped] = useState("");
  const [at, setAt] = useState(0);
  const box = useRef<HTMLDialogElement>(null);
  const navigate = useNavigate();
  const id = useId();
  const places = find(getIdentity()?.isAdmin ? [...PLACES, ...ADMIN_PLACES] : PLACES, typed);

  const show = () => {
    setTyped("");
    setAt(0);
    setOpen(true);
  };

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key.toLowerCase() !== "k" || !(event.ctrlKey || event.metaKey) || event.altKey || event.shiftKey) return;

      event.preventDefault(); // the browser's own search bar
      if (!disabled && !document.querySelector("dialog[open]")) show();
    };

    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [disabled]);

  useEffect(() => {
    const dialog = box.current;
    if (!open || !dialog || dialog.open) return;

    if (dialog.showModal) dialog.showModal();
    else dialog.setAttribute("open", ""); // no modal support (jsdom)
    dialog.querySelector("input")?.focus();
  }, [open]);

  const go = (place: Place | undefined) => {
    if (!place) return;

    setOpen(false);
    whenYes(canLeave(), () => {
      onDone?.();
      if (place.to !== NEW_CHAT) navigate(place.to);
      else if (onNewChat) onNewChat();
      else navigate("/chat", { state: { newChat: true } });
    });
  };

  const onKeyDown = (event: Key) => {
    if (event.nativeEvent.isComposing) return;

    if (event.key === "Enter") {
      event.preventDefault();
      go(places[at]);
    } else if ((event.key === "ArrowDown" || event.key === "ArrowUp") && places.length > 0) {
      event.preventDefault();
      setAt((at + (event.key === "ArrowDown" ? 1 : places.length - 1)) % places.length);
    }
  };

  return (
    <>
      <button type="button" className="jump-button" onClick={show} disabled={disabled} title={disabled ? "Wait for the answer to finish" : undefined} aria-keyshortcuts="Control+K Meta+K">
        <SearchIcon /> <span>Go to…</span> <kbd aria-hidden="true">{onMac ? "⌘ K" : "Ctrl K"}</kbd>
      </button>
      {open && createPortal(
        <dialog
          ref={box} className="jump" aria-label="Go to" onClose={() => setOpen(false)}
          onClick={(event) => {
            if (event.target === event.currentTarget) setOpen(false); // outside the box
          }}
        >
          <div className="jump-box">
            <label className="jump-field">
              <SearchIcon />
              <input
                role="combobox" aria-label="Where to?" aria-expanded="true" aria-controls={id} aria-autocomplete="list"
                aria-activedescendant={places[at] ? `${id}-${at}` : undefined}
                placeholder="Where to? Try “mood” or “budget”" autoComplete="off" spellCheck={false} maxLength={40} value={typed}
                onChange={(event) => {
                  setTyped(event.target.value);
                  setAt(0);
                }}
                onKeyDown={onKeyDown}
              />
            </label>
            <ul id={id} role="listbox" aria-label="Pages">
              {places.map((place, index) => (
                <li
                  key={place.label} id={`${id}-${index}`} role="option" aria-selected={index === at}
                  onMouseMove={() => setAt(index)} onClick={() => go(place)}
                >
                  {place.icon} <strong>{place.label}</strong> <span>{place.about}</span>
                </li>
              ))}
            </ul>
            {places.length === 0 && <p role="status">Nothing by that name. Try “study” or “spending”.</p>}
          </div>
        </dialog>,
        document.body,
      )}
    </>
  );
}
