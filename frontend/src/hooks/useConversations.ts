import { useCallback, useEffect, useRef, useState } from "react";
import type { Conversation, ServerConversation } from "../types";
import { UnauthorizedError, getConversations } from "../api";
import { safeGetJson, safeSetJson } from "../services/storage";
import { getIdentity } from "../services/identity";

const DEFAULT_TITLE = "New chat";

export type ListStatus = "loading" | "ready" | "error";

function userId(): string {
  return getIdentity()?.userId ?? "default";
}

const selectedKey = () => "day2.selected." + userId();
// Chats removed from the list stay hidden in this browser, so a page loaded
// before the deletion finished can not bring one back.
const hiddenKey = () => "day2.hidden." + userId();

function newRecord(id: string, spaceId: string | null): Conversation {
  const now = new Date().toISOString();
  return { id, title: DEFAULT_TITLE, createdAt: now, updatedAt: now, isLocal: true, spaceId };
}

function fromServer(item: ServerConversation): Conversation {
  return {
    id: item.id,
    title: item.title?.trim() || DEFAULT_TITLE,
    createdAt: item.created_at,
    updatedAt: item.updated_at,
    continuedFrom: item.continued_from ?? null,
    continuedTo: item.continued_to ?? null,
    spaceId: item.space_id || null,
  };
}

function isDefaultTitle(title: string): boolean {
  return title === DEFAULT_TITLE || title === "My Chat";
}

// "abc", or "abc (n)" when another chat has it: the same rule as the server's
// unique_title, so the list does not change when it is next loaded
function uniqueTitle(wanted: string, others: Conversation[]): string {
  const key = wanted.toLowerCase();
  let highest = 0;

  for (const { title } of others) {
    const numbered = /^(.*) \((\d+)\)$/.exec(title);
    if (title.toLowerCase() === key) highest = Math.max(highest, 1);
    else if (numbered && numbered[1].toLowerCase() === key) highest = Math.max(highest, Number(numbered[2]));
  }

  return highest === 0 ? wanted : `${wanted} (${highest + 1})`;
}

// Made in this browser and never sent a message: touchConversation renames a
// chat and moves its updatedAt the moment its first message is sent, so a
// chat whose message is still on its way is NOT blank.
function isBlank(conversation: Conversation): boolean {
  return (
    conversation.isLocal === true &&
    conversation.createdAt === conversation.updatedAt &&
    isDefaultTitle(conversation.title)
  );
}

// The list without blank chats, except the one about to be open
function withoutBlanks(list: Conversation[], openId: string): Conversation[] {
  const kept = list.filter((c) => c.id === openId || !isBlank(c));
  return kept.length === list.length ? list : kept;
}

// One page of the chats, of one space only when there is one
const loadPage = (spaceId: string | null, cursor?: string) =>
  spaceId ? getConversations(cursor, undefined, spaceId) : cursor ? getConversations(cursor) : getConversations();

// startFresh: stay on the new blank chat instead of reopening the last one.
// openId: the chat to open first (from the address) instead of the last one.
// spaceId: list only that space's chats, and make new ones in it (null = all of them, new ones in no space).
export function useConversations(onAuthError?: () => void, startFresh = false, spaceId: string | null = null, openId?: string) {
  const [fresh] = useState(startFresh);
  const firstRef = useRef(openId);
  // Start on a blank local chat. The server list is merged in when it arrives.
  const [initial, setInitial] = useState(() => newRecord(crypto.randomUUID(), spaceId));
  const [conversations, setConversations] = useState<Conversation[]>([initial]);
  const [selectedId, setSelectedId] = useState<string>(initial.id);
  // The open chat, for the list loader (which must not depend on it)
  const selectedRef = useRef(selectedId);
  // New chats whose title the server may still rewrite: chat id -> tries left
  const naming = useRef(new Map<string, number>());

  useEffect(() => {
    selectedRef.current = selectedId;
  }, [selectedId]);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [status, setStatus] = useState<ListStatus>("loading");
  const [loadingMore, setLoadingMore] = useState(false);

  // Another space: the same start as when the page opens. If the chat that was open is in that space too,
  // it is opened again when the list arrives.
  const [listedSpace, setListedSpace] = useState(spaceId);
  if (listedSpace !== spaceId) {
    const blank = newRecord(crypto.randomUUID(), spaceId);
    setListedSpace(spaceId);
    setInitial(blank);
    setConversations([blank]);
    setSelectedId(blank.id);
    setNextCursor(null);
    setStatus("loading");
  }

  // An answer for the space that was left must not be listed in this one
  const spaceRef = useRef(spaceId);

  useEffect(() => {
    spaceRef.current = spaceId;
  }, [spaceId]);

  const [hidden] = useState<Set<string>>(
    () => new Set(safeGetJson<string[]>(hiddenKey()) ?? []),
  );

  const onAuthErrorRef = useRef(onAuthError);

  useEffect(() => {
    onAuthErrorRef.current = onAuthError;
  }, [onAuthError]);

  const loadFirstPage = useCallback(() => {
    loadPage(spaceId)
      .then((page) => {
        if (spaceRef.current !== spaceId) return;

        const server = page.items.map(fromServer).filter((c) => !hidden.has(c.id));

        // Keep blank local chats on top, then the server's list
        setConversations((current) => {
          const locals = current.filter((c) => c.isLocal);
          const known = new Set(locals.map((c) => c.id));
          return [...locals, ...server.filter((c) => !known.has(c.id))];
        });
        setNextCursor(page.next_cursor);

        // Reopen the chat that was open last time (only if still on the blank
        // one). The blank start-up chat then leaves the list.
        const saved = firstRef.current ?? safeGetJson<string>(selectedKey());
        firstRef.current = undefined;
        if (!fresh && saved && server.some((c) => c.id === saved) && selectedRef.current === initial.id) {
          setSelectedId(saved);
          setConversations((current) => withoutBlanks(current, saved));
        }

        setStatus("ready");
      })
      .catch((error: unknown) => {
        if (error instanceof UnauthorizedError) onAuthErrorRef.current?.();
        if (spaceRef.current === spaceId) setStatus("error");
      });
  }, [fresh, hidden, initial.id, spaceId]);

  useEffect(() => {
    loadFirstPage();
  }, [loadFirstPage]);

  const retryLoad = useCallback(() => {
    setStatus("loading");
    loadFirstPage();
  }, [loadFirstPage]);

  // Next page of older chats ("Load more" in the sidebar)
  const loadMore = useCallback(async () => {
    if (!nextCursor || loadingMore) return;

    setLoadingMore(true);

    try {
      const page = await loadPage(spaceId, nextCursor);
      if (spaceRef.current !== spaceId) return;

      const more = page.items.map(fromServer).filter((c) => !hidden.has(c.id));

      setConversations((current) => {
        const known = new Set(current.map((c) => c.id));
        return [...current, ...more.filter((c) => !known.has(c.id))];
      });
      setNextCursor(page.next_cursor);
    } catch (error) {
      if (error instanceof UnauthorizedError) onAuthErrorRef.current?.();
      // otherwise the button stays, so the user can try again
    } finally {
      setLoadingMore(false);
    }
  }, [hidden, loadingMore, nextCursor, spaceId]);

  useEffect(() => {
    if (status === "ready") safeSetJson(selectedKey(), selectedId);
  }, [selectedId, status]);

  // Start a new chat (newest first) and open it. If the open chat is already
  // blank, it is reused instead of piling up empty chats.
  const createConversation = useCallback((): string => {
    const open = conversations.find((c) => c.id === selectedId);

    if (open && isBlank(open)) return open.id;

    const record = newRecord(crypto.randomUUID(), spaceId);

    setConversations((current) => [record, ...current]);
    setSelectedId(record.id);

    return record.id;
  }, [conversations, selectedId, spaceId]);

  // Opening another chat drops a blank one from the list: "New chat" then
  // another chat leaves nothing behind. Only the open chat may be blank.
  const selectConversation = useCallback((id: string) => {
    setSelectedId(id);
    setConversations((current) => withoutBlanks(current, id));
  }, []);

  // The first message becomes the title; every message moves the chat to the top
  const touchConversation = useCallback((id: string, firstMessage?: string) => {
    const title = firstMessage?.replace(/\s+/g, " ").trim().slice(0, 40);
    if (title && selectedRef.current === id && !naming.current.has(id)) naming.current.set(id, 0);

    setConversations((current) => {
      const target = current.find((c) => c.id === id);
      if (!target) return current;

      const updated: Conversation = {
        ...target,
        title:
          isDefaultTitle(target.title) && title
            ? uniqueTitle(title, current.filter((c) => c.id !== id))
            : target.title,
        updatedAt: new Date().toISOString(),
      };

      return [updated, ...current.filter((c) => c.id !== id)];
    });
  }, []);

  // The server names a new chat shortly after its first answers: fetch that name
  const fetchTitle = useCallback((id: string) => {
    window.setTimeout(() => {
      loadPage(spaceRef.current)
        .then((page) => {
          const title = page.items.find((item) => item.id === id)?.title?.trim();
          if (title) setConversations((current) => current.map((c) => (c.id === id ? { ...c, title } : c)));
        })
        .catch(() => {}); // the first message stays as the title
    }, 4000);
  }, []);

  // The server has now stored a message for this chat
  const markSynced = useCallback((id: string) => {
    const tries = naming.current.get(id);

    if (tries !== undefined && tries < 3) {
      naming.current.set(id, tries + 1);
      fetchTitle(id);
    }

    setConversations((current) =>
      current.map((c) => (c.id === id && c.isLocal ? { ...c, isLocal: false } : c)),
    );
  }, [fetchTitle]);

  // A long chat was continued: the new chat joins the list, both chats point at
  // each other, and the new chat opens.
  const addContinuedConversation = useCallback(
    (oldId: string, created: { conversation_id: string; title: string }) => {
      const now = new Date().toISOString();

      setConversations((current) => {
        const linked = current.map((c) =>
          c.id === oldId ? { ...c, continuedTo: created.conversation_id } : c,
        );

        if (linked.some((c) => c.id === created.conversation_id)) return linked;

        return [
          {
            id: created.conversation_id,
            title: created.title || DEFAULT_TITLE,
            createdAt: now,
            updatedAt: now,
            continuedFrom: oldId,
            continuedTo: null,
            spaceId: current.find((c) => c.id === oldId)?.spaceId ?? null, // the server keeps it in the same space
          },
          ...linked,
        ];
      });
      setSelectedId(created.conversation_id);
    },
    [],
  );

  // The chat was moved to another space (MoveToSpace.tsx did the work). It leaves a list that shows only the
  // space it was in; if it was open, a new chat opens instead.
  const setConversationSpace = useCallback((id: string, target: string | null) => {
    const shown = spaceRef.current;

    if (shown === null || shown === target) {
      setConversations((current) => current.map((c) => (c.id === id ? { ...c, spaceId: target } : c)));
      return;
    }

    if (selectedRef.current !== id) {
      setConversations((current) => current.filter((c) => c.id !== id));
      return;
    }

    const blank = newRecord(crypto.randomUUID(), shown);
    setConversations((current) => [blank, ...current.filter((c) => c.id !== id)]);
    setSelectedId(blank.id);
  }, []);

  // Takes the chat off the list. Deleting it on the server is the caller's job
  // (deleteChat in api.ts), done first.
  const deleteConversation = useCallback(
    (id: string) => {
      hidden.add(id);
      safeSetJson(hiddenKey(), [...hidden]);

      // The server clears the links of a deleted chat; do the same here
      const remaining = conversations
        .filter((c) => c.id !== id)
        .map((c) => ({
          ...c,
          continuedFrom: c.continuedFrom === id ? null : c.continuedFrom,
          continuedTo: c.continuedTo === id ? null : c.continuedTo,
        }));

      if (remaining.length === 0) {
        const record = newRecord(crypto.randomUUID(), spaceId);

        setConversations([record]);
        setSelectedId(record.id);
        return;
      }

      setConversations(remaining);

      if (id === selectedId) setSelectedId(remaining[0].id);
    },
    [conversations, hidden, selectedId, spaceId],
  );

  return {
    conversations,
    selectedId,
    status,
    hasMore: nextCursor !== null,
    loadingMore,
    loadMore,
    retryLoad,
    createConversation,
    selectConversation,
    touchConversation,
    markSynced,
    addContinuedConversation,
    setConversationSpace,
    deleteConversation,
  };
}