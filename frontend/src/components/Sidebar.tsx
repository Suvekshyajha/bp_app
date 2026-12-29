import { Fragment } from "react";
import type { Conversation } from "../types";
import type { ListStatus } from "../hooks/useConversations";
import { MoveToSpace } from "./MoveToSpace";
import { chatGroups } from "../services/chatGroups";
import { NewChatRow } from "./NewChatRow";
import { SideRail } from "./SideRail";
import { SpaceSwitcher } from "./SpaceSwitcher";
import { ArrowRightIcon, ColumnIcon, TrashIcon } from "./Icons";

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
  onFold,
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
  onFold?: () => void; // hides the column of chats
}) {
  return (
    <SideRail current="chat" displayName={displayName} waiting={answering} locked={locked} onNewChat={onNew} onLogout={onLogout}>
      <aside className="sidebar" aria-label="Conversations">
      <div className="sidebar-head">
        <strong>Chats</strong>
        {onFold && <button type="button" className="fold-button" onClick={onFold} aria-label="Hide the chats" title="Hide the chats"><ColumnIcon /></button>}
      </div>
      <NewChatRow onNew={onNew} disabled={locked} waiting={locked || answering} />
      <SpaceSwitcher disabled={locked || answering} />
      <nav className="conversation-nav" aria-label="Your conversations">
        {chatGroups(conversations).map((group) => (
          <Fragment key={group.name}>
        <p className="conversation-heading">{group.name}</p>
        {group.chats.map((conversation) => (
          <div className={"conversation-item " + (conversation.id === selectedId ? "is-active" : "")} key={conversation.id}>
            <button
              type="button"
              className="conversation-select"
              aria-current={conversation.id === selectedId ? "page" : undefined}
              onClick={() => onSelect(conversation.id)}
              disabled={locked}
            >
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
          </Fragment>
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
      {onOpenMemory && (
        <button type="button" className="memory-button" onClick={onOpenMemory}>What the AI remembers <ArrowRightIcon /></button>
      )}
      </aside>
    </SideRail>
  );
}
