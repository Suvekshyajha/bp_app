import { useCallback, useRef, useState, type RefObject } from "react";
import { UnauthorizedError, setMessageForgotten } from "../api";
import type { Notice } from "./useDocuments";
import { ask } from "../services/confirm";
import type { useChatMessages } from "./useChatMessages";

// Forgetting a question with its answer, and the short notices about it
export function useForgetting({ selectedId, sendingRef, messages, updateMessage, dismissDocumentNotice, onLogout }: {
  selectedId: string;
  sendingRef: RefObject<Set<string>>;
  dismissDocumentNotice: (id: number) => void;
  onLogout: () => void;
} & Pick<ReturnType<typeof useChatMessages>, "messages" | "updateMessage">) {
  // Messages about forgetting. Negative ids never clash with document notices.
  const [memoryNotices, setMemoryNotices] = useState<Notice[]>([]);
  const memoryNoticeId = useRef(0);

  const showMemoryNotice = useCallback((kind: Notice["kind"], message: string) => {
    memoryNoticeId.current -= 1;
    const id = memoryNoticeId.current;

    setMemoryNotices((current) => [...current, { id, kind, message }]);
  }, []);

  const dismissNotice = useCallback(
    (id: number) => {
      if (id < 0) {
        setMemoryNotices((current) => current.filter((item) => item.id !== id));
      } else {
        dismissDocumentNotice(id);
      }
    },
    [dismissDocumentNotice],
  );

  // Forget a question and its answer, or remember them again.
  // Returns false if the user said no or it can not be done now.
  const handleForget = useCallback(
    async (messageId: string, forgotten: boolean): Promise<boolean> => {
      const conversationId = selectedId;
      const index = messages.findIndex((message) => message.id === messageId);

      if (index === -1 || sendingRef.current.has(conversationId)) return false;

      if (
        forgotten &&
        !(await ask({
          title: "Forget this message and its reply?",
          text:
            "The AI will no longer use them in this chat or any other chat. " +
            "They stay visible here, and you can undo this with Remember.\n\n" +
            "Other replies that already repeated this information are not changed.",
          action: "Forget",
        }))
      ) {
        return false;
      }

      const reply = messages[index + 1];
      const ids = reply?.role === "assistant" ? [messageId, reply.id] : [messageId];

      setMessageForgotten(conversationId, messageId, forgotten)
        .then(() => {
          ids.forEach((id) =>
            updateMessage(conversationId, id, (message) => ({ ...message, forgotten })),
          );
          showMemoryNotice(
            "success",
            forgotten
              ? "Forgotten. The AI will no longer use that message or its reply."
              : "The AI can use that message and its reply again.",
          );
        })
        .catch((error: unknown) => {
          if (error instanceof UnauthorizedError) {
            onLogout();
            return;
          }

          showMemoryNotice(
            "error",
            "Could not change what the AI remembers. Nothing was changed on screen; please try again.",
          );
        });

      return true;
    },
    [messages, onLogout, selectedId, sendingRef, showMemoryNotice, updateMessage],
  );

  return { memoryNotices, showMemoryNotice, dismissNotice, handleForget };
}
