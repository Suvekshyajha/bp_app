import { useEffect, useRef } from "react";
import { useNavigate, useNavigationType, useParams } from "react-router-dom";
import type { Conversation } from "../types";
import type { ListStatus } from "./useConversations";

const MAX_PAGES = 10; // older pages looked through for the chat an address names

// Keeps /chat/<id> and the open chat the same, so Back and Forward go from chat to chat. A chat with nothing in it
// is plain /chat. An address that names no chat of this user changes back to the open one: only ids that the
// server listed are ever opened.
export function useChatAddress({ selectedId, conversations, status, hasMore, loadingMore, loadMore, select, create, inSpace, leaveSpace }: {
  selectedId: string;
  conversations: Conversation[];
  status: ListStatus;
  hasMore: boolean;
  loadingMore: boolean;
  loadMore: () => Promise<void>;
  select: (id: string) => void;
  create: () => string;
  inSpace: boolean;
  leaveSpace: () => void;
}) {
  const { chatId } = useParams();
  const navigate = useNavigate();
  const arrived = useNavigationType();
  const handled = useRef<string | null | undefined>(null); // the address last acted on; null = none yet
  const lastOpen = useRef(selectedId);
  const pages = useRef(0);

  useEffect(() => {
    if (status !== "ready" || loadingMore) return;

    const open = conversations.find((chat) => chat.id === selectedId);
    const shown = !open || open.isLocal ? undefined : selectedId;
    const follow = (replace: boolean) => {
      handled.current = shown;
      lastOpen.current = selectedId;
      pages.current = 0;
      navigate(shown ? "/chat/" + shown : "/chat", { replace });
    };

    if (chatId === shown) {
      handled.current = chatId;
      lastOpen.current = selectedId;
      pages.current = 0;
      return;
    }

    // The open chat changed. The same chat under a new address (its first message was saved) is not a step
    if (handled.current === chatId) return follow(lastOpen.current === selectedId);

    if (!chatId) {
      const back = handled.current !== null && arrived === "POP";
      if (!back) return follow(true); // the page just opened, or its own link was pressed

      handled.current = undefined;
      lastOpen.current = create();
      return;
    }

    if (conversations.some((chat) => chat.id === chatId && !chat.isLocal)) {
      handled.current = chatId;
      lastOpen.current = chatId;
      pages.current = 0;
      select(chatId);
    } else if (hasMore && pages.current < MAX_PAGES) {
      pages.current += 1;
      void loadMore();
    } else if (inSpace) {
      pages.current = 0;
      leaveSpace(); // it may be a chat of another space
    } else {
      follow(true);
    }
  }, [arrived, chatId, conversations, create, hasMore, inSpace, leaveSpace, loadMore, loadingMore, navigate, select, selectedId, status]);
}
