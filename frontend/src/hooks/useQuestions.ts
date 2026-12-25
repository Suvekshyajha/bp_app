import { useCallback, type RefObject } from "react";
import type { WebChoice } from "../components/webMode";
import type { Notice } from "./useDocuments";
import type { DocumentInfo } from "../types";
import { isForgetCommand } from "../services/forgetCommand";
import type { useChatMessages } from "./useChatMessages";
import type { useSendMessage } from "./useSendMessage";

// What the user can do with a question: ask it, try it again, change it, or have it answered anew
export function useQuestions({
  selectedId, draft, setDraft, documents, selectedDocIds, messageDocsRef, setPickedDocIds, setDocsOpen,
  handleForget, showMemoryNotice, touchConversation, sendingRef, cooldownSeconds, sendExistingMessage,
  messages, historyStatus, addMessage, updateMessage, removeAfter,
}: {
  selectedId: string;
  draft: string;
  setDraft: (text: string) => void;
  documents: DocumentInfo[];
  selectedDocIds: readonly string[];
  messageDocsRef: RefObject<Map<string, readonly string[]>>;
  setPickedDocIds: (ids: readonly string[]) => void;
  setDocsOpen: (open: boolean) => void;
  handleForget: (messageId: string, forgotten: boolean) => Promise<boolean>;
  showMemoryNotice: (kind: Notice["kind"], message: string) => void;
  touchConversation: (id: string, firstMessage?: string) => void;
} & Pick<ReturnType<typeof useSendMessage>, "sendingRef" | "cooldownSeconds" | "sendExistingMessage">
  & Pick<ReturnType<typeof useChatMessages>, "messages" | "historyStatus" | "addMessage" | "updateMessage" | "removeAfter">) {
  // Send a brand-new message.
  const handleSend = useCallback(
    (rawText?: string) => {
      const query = (rawText ?? draft).trim().slice(0, 4000);

      if (!query || sendingRef.current.has(selectedId) || !selectedId) {
        return;
      }

      // "forget this" is not sent to the AI: it forgets the last question
      if (historyStatus === "ready" && isForgetCommand(query)) {
        const target = [...messages]
          .reverse()
          .find(
            (message) =>
              message.role === "user" &&
              !message.forgotten &&
              message.status !== "failed",
          );

        if (!target) {
          showMemoryNotice("info", "There is no earlier message in this chat to forget.");
          setDraft("");
        } else {
          void handleForget(target.id, true).then((done) => {
            if (done) setDraft("");
          });
        }

        return;
      }

      // Wait until history is loaded and respect the rate limit.
      if (historyStatus !== "ready" || cooldownSeconds > 0) {
        return;
      }

      const messageId = crypto.randomUUID();
      const conversationId = selectedId;

      const attachments = selectedDocIds
        .map((id) => documents.find((item) => item.id === id))
        .filter((item): item is NonNullable<typeof item> => item !== undefined)
        .map((item) => ({ document_id: item.id, filename: item.filename }));

      addMessage(conversationId, {
        id: messageId,
        role: "user",
        content: query,
        createdAt: new Date().toISOString(),
        status: "pending",
        ...(attachments.length > 0 ? { attachments } : {}),
      });

      touchConversation(conversationId, query);
      setDraft("");
      // The documents popover has done its job once the question is sent
      setDocsOpen(false);

      // The chosen documents go with this question and leave the chat box
      messageDocsRef.current.set(messageId, selectedDocIds);
      setPickedDocIds([]);

      void sendExistingMessage(query, messageId, conversationId);
    },
    [
      addMessage,
      cooldownSeconds,
      documents,
      draft,
      handleForget,
      historyStatus,
      messages,
      selectedDocIds,
      selectedId,
      messageDocsRef,
      sendExistingMessage,
      sendingRef,
      setDocsOpen,
      setDraft,
      setPickedDocIds,
      showMemoryNotice,
      touchConversation,
    ],
  );

  // Retry a user message that failed, or the last one if it got no answer.
  const handleRetry = useCallback(
    (messageId: string) => {
      const failedMessage = messages.find(
        (message) => message.id === messageId,
      );

      if (
        cooldownSeconds > 0 ||
        sendingRef.current.has(selectedId)
      ) {
        return;
      }

      // Only the last message may be retried without having failed: the
      // server drops everything after the message it answers again.
      const unanswered = messages[messages.length - 1]?.id === messageId;

      if (
        !failedMessage ||
        failedMessage.role !== "user" ||
        (failedMessage.status !== "failed" && !unanswered)
      ) {
        return;
      }

      touchConversation(selectedId);

      void sendExistingMessage(
        failedMessage.content,
        failedMessage.id,
        selectedId,
      );
    },
    [
      cooldownSeconds,
      messages,
      selectedId,
      sendExistingMessage,
      sendingRef,
      touchConversation,
    ],
  );

  // Edit an existing user message and generate a new response.
  const handleEdit = useCallback(
    (messageId: string, text: string): boolean => {
      const editedMessage = messages.find(
        (message) => message.id === messageId,
      );

      const query = text.trim().slice(0, 4000);

      if (
        !query ||
        !selectedId ||
        cooldownSeconds > 0 ||
        sendingRef.current.has(selectedId)
      ) {
        return false;
      }

      if (!editedMessage || editedMessage.role !== "user") {
        return false;
      }

      // Remove the old assistant response and all messages after
      // the message being edited.
      removeAfter(selectedId, messageId);

      // Update the existing user message with the edited text.
      updateMessage(selectedId, messageId, (message) => ({
        ...message,
        content: query,
        status: "pending",
        error: undefined,
      }));

      touchConversation(selectedId, query);

      // Generate a new response using the edited text.
      void sendExistingMessage(query, messageId, selectedId);

      return true;
    },
    [
      cooldownSeconds,
      messages,
      removeAfter,
      selectedId,
      sendExistingMessage,
      sendingRef,
      touchConversation,
      updateMessage,
    ],
  );

  // Regenerate the assistant response for the preceding user message.
  const handleRegenerate = useCallback(
    (assistantMessageId: string, web?: WebChoice) => {
      if (
        !selectedId ||
        cooldownSeconds > 0 ||
        sendingRef.current.has(selectedId)
      ) {
        return;
      }

      const assistantIndex = messages.findIndex(
        (message) => message.id === assistantMessageId,
      );

      if (assistantIndex === -1 || assistantIndex === 0) {
        return;
      }

      const assistantMessage = messages[assistantIndex];
      const userMessage = messages[assistantIndex - 1];

      // Regenerate is only valid for an assistant message
      // immediately following a user message.
      if (
        assistantMessage.role !== "assistant" ||
        userMessage.role !== "user"
      ) {
        return;
      }

      // Keep the user message but remove the old assistant response
      // and anything that came after it.
      removeAfter(selectedId, userMessage.id);

      touchConversation(selectedId);

      // Generate a fresh assistant response (true = do not replay the old one).
      void sendExistingMessage(
        userMessage.content,
        userMessage.id,
        selectedId,
        true,
        web,
      );
    },
    [
      cooldownSeconds,
      messages,
      removeAfter,
      selectedId,
      sendExistingMessage,
      sendingRef,
      touchConversation,
    ],
  );

  // A new answer to the newest question, this time searching the web
  const handleSearchWeb = useCallback(
    (assistantMessageId: string) => {
      handleRegenerate(assistantMessageId, "always");
    },
    [handleRegenerate],
  );

  return { handleSend, handleRetry, handleEdit, handleRegenerate, handleSearchWeb };
}
