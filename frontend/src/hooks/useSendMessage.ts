import { useCallback, useEffect, useRef, useState, type RefObject } from "react";
import { webModeToSend, type WebChoice } from "../components/webMode";
import type { Conversation } from "../types";
import type { useChatMessages } from "./useChatMessages";
import { RateLimitError, type useChatSocket } from "./useChatSocket";

// Sends one question and streams its answer into the chat. Keeps which chats are waiting, and the pause after a
// rate limit.
export function useSendMessage({
  selectedId, conversations, selectedDocIds, messageDocsRef, webMode, setWebMode, send, markSynced,
  addMessage, updateMessage, removeMessage,
}: {
  selectedId: string;
  conversations: Conversation[];
  selectedDocIds: readonly string[];
  messageDocsRef: RefObject<Map<string, readonly string[]>>;
  webMode: WebChoice;
  setWebMode: (mode: WebChoice) => void;
  send: ReturnType<typeof useChatSocket>["send"];
  markSynced: (id: string) => void;
} & Pick<ReturnType<typeof useChatMessages>, "addMessage" | "updateMessage" | "removeMessage">) {
  // Which chats are waiting for an answer.
  // Several chats can wait at the same time.
  const [sendingIds, setSendingIds] = useState<ReadonlySet<string>>(new Set());
  const sendingRef = useRef<Set<string>>(new Set());

  // After a rate-limit response, sending is paused until this time.
  const [cooldownUntil, setCooldownUntil] = useState(0);
  const [now, setNow] = useState(() => Date.now());

  const cooldownSeconds = Math.max(
    0,
    Math.ceil((cooldownUntil - now) / 1000),
  );

  useEffect(() => {
    if (cooldownUntil <= Date.now()) return;

    const timer = window.setInterval(() => {
      const current = Date.now();
      setNow(current);

      if (current >= cooldownUntil) {
        window.clearInterval(timer);
      }
    }, 500);

    return () => window.clearInterval(timer);
  }, [cooldownUntil]);

  const isSending = sendingIds.has(selectedId);

  const markSending = useCallback((id: string, on: boolean) => {
    if (on) {
      sendingRef.current.add(id);
    } else {
      sendingRef.current.delete(id);
    }

    setSendingIds(new Set(sendingRef.current));
  }, []);

  // Sends a message and streams the assistant response.
  // Can also be used to retry an existing user message.
  //
  // messageId is the idempotency key. It is sent with every request, so if
  // the same question reaches the server twice (a retry after the connection
  // dropped) it gets the saved answer back instead of a second one.
  // regenerate = true means "I want a NEW answer to this same question".
  const sendExistingMessage = useCallback(
    async (
      query: string,
      messageId: string,
      conversationId: string,
      regenerate = false,
      web: WebChoice = webMode,
    ) => {
      if (sendingRef.current.has(conversationId)) return;

      markSending(conversationId, true);

      // A question from before a reload has no record: use what is ticked now
      const documentIds =
        messageDocsRef.current.get(messageId) ?? selectedDocIds;

      if (web === "always") setWebMode("off");

      // Only a new chat is made in a space; one the server has keeps its own
      const chat = conversations.find((item) => item.id === conversationId);
      const newChatSpace = chat?.isLocal ? chat.spaceId : null;

      updateMessage(conversationId, messageId, (message) => ({
        ...message,
        status: "pending",
        error: undefined,
      }));

      // The assistant bubble is created when the first token arrives.
      const assistantId = crypto.randomUUID();
      let started = false;

      const handleToken = (token: string) => {
        if (!started) {
          started = true;

          addMessage(conversationId, {
            id: assistantId,
            role: "assistant",
            content: token,
            createdAt: new Date().toISOString(),
          });
        } else {
          updateMessage(conversationId, assistantId, (message) => ({
            ...message,
            content: message.content + token,
          }));
        }
      };

      try {
        const response = await send(
          {
            query,
            conversation_id: conversationId,
            user_message_id: messageId,
            regenerate,
            // Left out when no document was chosen: the server then searches
            // all the user's documents
            ...(documentIds.length > 0
              ? { document_ids: [...documentIds] }
              : {}),
            ...webModeToSend(web),
            ...(newChatSpace ? { space_id: newChatSpace } : {}),
            // Journal entries offered from this message are dated in it
            time_zone: Intl.DateTimeFormat().resolvedOptions().timeZone,
          },
          handleToken,
        );

        updateMessage(conversationId, messageId, (message) => ({
          ...message,
          status: "sent",
          error: undefined,
        }));

        markSynced(conversationId);

        if (started) {
          // Finish the assistant bubble we were streaming into.
          // Take the server's id, so a facts proposal can find this answer
          updateMessage(conversationId, assistantId, (message) => ({
            ...message,
            id: response.assistant_message_id || message.id,
            content: response.answer,
            context: response.results,
          }));
        } else if (response.answer) {
          addMessage(conversationId, {
            id: response.assistant_message_id || assistantId,
            role: "assistant",
            content: response.answer,
            createdAt: new Date().toISOString(),
            context: response.results,
          });
        }
      } catch (error) {
        // Remove a partially written answer if the request fails.
        if (started) {
          removeMessage(conversationId, assistantId);
        }

        if (error instanceof RateLimitError) {
          const until = Date.now() + error.retryAfter * 1000;
          setNow(Date.now());
          setCooldownUntil(until);
        }

        const message =
          error instanceof Error
            ? error.message
            : "Something went wrong while sending your message.";

        updateMessage(conversationId, messageId, (current) => ({
          ...current,
          status: "failed",
          error: message,
        }));
      } finally {
        markSending(conversationId, false);
      }
    },
    [
      addMessage,
      conversations,
      markSending,
      markSynced,
      messageDocsRef,
      removeMessage,
      selectedDocIds,
      send,
      setWebMode,
      updateMessage,
      webMode,
    ],
  );

  return { sendingRef, sendingIds, isSending, cooldownSeconds, sendExistingMessage };
}
