import { Link } from "react-router-dom";
import type { Conversation } from "../types";
import type { ListStatus } from "../hooks/useConversations";
import { MoveToSpace } from "./MoveToSpace";
import { Avatar } from "./Avatar";
import { QuickJump } from "./QuickJump";
import { SpaceSwitcher } from "./SpaceSwitcher";
import { ChartIcon, FileIcon, InfoIcon, LogoIcon, JournalIcon, LogoutIcon, PlusIcon, ThreadIcon, TrashIcon, StudyIcon, WalletIcon } from "./Icons";

export function Sidebar({
  conversations,
  selectedId,
  displayName,
  locked,
  answering = false,
  status,
  hasMore,
  loadingMore,
  onNew,
  onSelect,
  onDelete,
  onMoved,
  onMoveError,
  onLoadMore,
  onReload,
  onLogout,
  onOpenMemory,
}: {
  conversations: Conversation[];
  selectedId: string;
  displayName: string;
  locked: boolean;
  answering?: boolean;
  status: ListStatus;
  hasMore: boolean;
  loadingMore: boolean;
  onNew: () => void;
  onSelect: (id: string) => void;
  onDelete: (id: string) => void;
  onMoved?: (id: string, spaceId: string | null) => void;
  onMoveError?: (message: string) => void;
  onLoadMore: () => void;
  onReload: () => void;
  onLogout: () => void;
  onOpenMemory?: () => void;
}) {
  return (
    <aside className="sidebar" aria-label="Conversations">
      <div className="sidebar-brand"><div className="brand-mark"><LogoIcon /></div><span className="brand-name">Info<strong>Mate</strong></span></div>
      <button type="button" className="new-chat-button" onClick={onNew} disabled={locked}>
        <PlusIcon /> New chat
      </button>
      <QuickJump disabled={locked || answering} onNewChat={onNew} />
      <SpaceSwitcher disabled={locked || answering} />
      {answering ? (
        // Leaving the chat now would cut the answer off
        <div className="section-links">
          <button type="button" className="library-link" disabled title="Wait for the answer to finish"><FileIcon /> Library</button>
          <button type="button" className="library-link" disabled title="Wait for the answer to finish"><JournalIcon /> Journal</button>
          <button type="button" className="library-link" disabled title="Wait for the answer to finish"><WalletIcon /> Tracker</button>
          <button type="button" className="library-link" disabled title="Wait for the answer to finish"><StudyIcon /> Study</button>
          <button type="button" className="library-link" disabled title="Wait for the answer to finish"><ChartIcon /> Insights</button>
        </div>
      ) : (
        <div className="section-links">
          <Link to="/library" className="library-link"><FileIcon /> Library</Link>
          <Link to="/journal" className="library-link"><JournalIcon /> Journal</Link>
          <Link to="/expenses" className="library-link"><WalletIcon /> Tracker</Link>
          <Link to="/study" className="library-link"><StudyIcon /> Study</Link>
          <Link to="/insights" className="library-link"><ChartIcon /> Insights</Link>
        </div>
      )}
      <div className="conversation-heading">YOUR CHATS <span>{conversations.length}{hasMore ? "+" : ""}</span></div>
      <nav className="conversation-nav" aria-label="Your conversations">
        {conversations.map((conversation) => (
          <div className={"conversation-item " + (conversation.id === selectedId ? "is-active" : "")} key={conversation.id}>
            <button
              type="button"
              className="conversation-select"
              aria-current={conversation.id === selectedId ? "page" : undefined}
              onClick={() => onSelect(conversation.id)}
              disabled={locked}
            >
              <span className="conversation-icon" aria-hidden="true"><ThreadIcon /></span>
              <span className="conversation-title">{conversation.title}</span>
            </button>
            {/* A chat the server has not seen yet has nothing to move */}
            {!conversation.isLocal && onMoved && (
              <MoveToSpace
                compact
                kind="chat"
                id={conversation.id}
                name={conversation.title}
                spaceId={conversation.spaceId}
                disabled={locked || answering}
                onMoved={(spaceId) => onMoved(conversation.id, spaceId)}
                onError={(message) => onMoveError?.(message)}
              />
            )}
            <button
              type="button"
              className="delete-chat-button"
              aria-label={"Delete " + conversation.title}
              title="Delete conversation"
              onClick={() => onDelete(conversation.id)}
              disabled={locked}
            ><TrashIcon /></button>
          </div>
        ))}
        {status === "loading" && <p className="list-note">Loading chats…</p>}
        {status === "error" && (
          <p className="list-note">
            Could not load your chats.{" "}
            <button type="button" className="load-more-button" onClick={onReload}>Retry</button>
          </p>
        )}
        {hasMore && (
          <button type="button" className="load-more-button" onClick={onLoadMore} disabled={loadingMore || locked}>
            {loadingMore ? "Loading…" : "Load more chats"}
          </button>
        )}
      </nav>
      <div className="sidebar-bottom">
        {onOpenMemory && (
          <button type="button" className="memory-button" onClick={onOpenMemory}>
            What the AI remembers
          </button>
        )}
        <div className="demo-note"><InfoIcon /><p>Your chats are saved on the server and load as you scroll.</p></div>
        <div className="account-row">
          <Avatar name={displayName} />
          {locked || answering ? (
            // Leaving now would cut the answer off
            <div className="account-copy"><strong>{displayName}</strong><span>Account settings</span></div>
          ) : (
            <Link to="/account" className="account-copy account-link" aria-label="Account settings">
              <strong>{displayName}</strong><span>Account settings</span>
            </Link>
          )}
          <button type="button" className="logout-button" onClick={onLogout} disabled={locked} aria-label="Log out" title="Log out"><LogoutIcon /></button>
        </div>
      </div>
    </aside>
  );
}