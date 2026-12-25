import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ask } from "../services/confirm";
import { useLocation, useNavigate, useParams } from "react-router-dom";
import type { BudgetCardData, BudgetTickResult, FactProposal, Identity } from "../types";
import {
  UnauthorizedError,
  continueConversation,
  deleteChat,
  getHealth,
  setMessageForgotten,
  tickBudgetItem,
} from "../api";
import { mergeCard, mergeCards } from "../components/budgetCards";
import { isForgetCommand } from "../services/forgetCommand";
import { RateLimitError, useChatSocket } from "../hooks/useChatSocket";
import { useChatAddress } from "../hooks/useChatAddress";
import { useConversations } from "../hooks/useConversations";
import { useSideMenu } from "../hooks/useSideMenu";
import { useSpace } from "../hooks/useSpace";
import { useChatMessages } from "../hooks/useChatMessages";
import { useDocuments, type Notice } from "../hooks/useDocuments";
import { Sidebar } from "../components/Sidebar";
import { ConnectionStatus } from "../components/ConnectionStatus";
import { ErrorBanner } from "../components/ErrorBanner";
import { MessageList } from "../components/MessageList";
import { ChatInput } from "../components/ChatInput";
import { WebSearchSwitch } from "../components/WebSearchSwitch";
import { webModeToSend, type WebChoice } from "../components/webMode";
import { ContinueBanner } from "../components/ContinueBanner";
import { ContinuedFromLink } from "../components/ContinuedFromLink";
import { DocumentPanel } from "../components/DocumentPanel";
import { usePageTitle } from "../hooks/usePageTitle";
import { Toasts } from "../components/toasts";
import { PrivacyNote } from "../components/PrivacyNote";
import { MemoryPanel } from "../components/MemoryPanel";
import { ThemeToggle } from "../components/ThemeToggle";
import {
  CloseIcon,
  FileIcon,
  MenuIcon,
  PaperclipIcon,
} from "../components/Icons";
import { STATUS_LABELS, isBusy } from "../components/documentStatus";
import { ACCEPTED_EXTENSIONS } from "../services/documentLimits";

export function ChatPage({
  identity,
  onLogout,
}: {
  identity: Identity;
  onLogout: () => void;
}) {
  // "New chat" pressed on the Library or Journal page
  const location = useLocation();
  usePageTitle("Chat");
  const navigate = useNavigate();
  const askedForNew = (location.state as { newChat?: boolean } | null)?.newChat === true;

  useEffect(() => {
    // Used once: reloading the page must not start yet another chat
    if (askedForNew) navigate(location.pathname, { replace: true, state: null });
  }, [askedForNew, location.pathname, navigate]);

  const { spaces, active, setActive } = useSpace();
  const { chatId } = useParams();

  const {
    conversations,
    selectedId,
    status: listStatus,
    hasMore,
    loadingMore,
    loadMore,
    retryLoad: retryConversations,
    createConversation,
    selectConversation,
    touchConversation,
    markSynced,
    addContinuedConversation,
    setConversationSpace,
    deleteConversation,
  } = useConversations(onLogout, askedForNew, active, chatId);

  useChatAddress({
    selectedId, conversations, status: listStatus, hasMore, loadingMore, loadMore,
    select: selectConversation, create: createConversation,
    inSpace: active !== null, leaveSpace: useCallback(() => setActive(null), [setActive]),
  });

  const selectedConversation = conversations.find(
    (conversation) => conversation.id === selectedId,
  );

  // The open chat's own space: its answers use only what is in it, whatever the list shows
  const chatSpace = spaces.find((space) => space.id === selectedConversation?.spaceId) ?? null;

  // A brand-new chat the server has not seen has no history to load.
  const selectedIsLocal = selectedConversation?.isLocal ?? false;

  const {
    messages,
    historyStatus,
    hasEarlier,
    loadingEarlier,
    loadEarlier,
    retryLoad: retryMessages,
    addMessage,
    updateMessage,
    removeMessage,
    removeAfter,
    removeChat,
    setExchangeForgotten,
  } = useChatMessages(selectedId, selectedIsLocal, onLogout);

  // Facts proposed after an answer: shown on that answer until decided
  const handleFactsProposed = useCallback(
    (conversationId: string, proposal: FactProposal) => {
      updateMessage(conversationId, proposal.assistant_message_id, (message) => ({
        ...message,
        proposal,
      }));
    },
    [updateMessage],
  );

  // A list's budget shown after an answer: kept on that answer
  const handleBudgetCard = useCallback(
    (conversationId: string, assistantMessageId: string, card: BudgetCardData) => {
      updateMessage(conversationId, assistantMessageId, (message) => ({
        ...message,
        cards: mergeCard(message.cards, card),
      }));
    },
    [updateMessage],
  );

  const { status, send, cancel } = useChatSocket(onLogout, handleFactsProposed, handleBudgetCard);

  // The user decided: the card goes, and what was kept is noted on the answer
  const handleProposalResolved = useCallback(
    (
      messageId: string, remembered: string[], journaled: number, recorded: number, listId?: string,
      cards?: BudgetCardData[],
    ) => {
      updateMessage(selectedId, messageId, (message) => ({
        ...message,
        proposal: undefined,
        remembered: remembered.length > 0 ? remembered : undefined,
        journaled: journaled > 0 ? journaled : undefined,
        recorded: recorded > 0 ? recorded : undefined,
        recordedList: listId,
        // The budgets of the lists the records went into
        cards: cards?.length ? mergeCards(message.cards, cards) : message.cards,
      }));
    },
    [selectedId, updateMessage],
  );

  // An item ticked on a budget card: the confirmation joins the chat, with the new card
  const handleBudgetTick = useCallback(
    async (recordId: string, done: boolean, amount?: string): Promise<BudgetTickResult> => {
      const chatId = selectedId;
      const result = await tickBudgetItem(recordId, {
        conversation_id: chatId, done, ...(amount ? { amount } : {}),
      });

      if (result.message_id && result.card) {
        addMessage(chatId, {
          id: result.message_id,
          role: "assistant",
          content: result.text,
          createdAt: new Date().toISOString(),
          cards: [result.card],
        });
      }

      return result;
    },
    [addMessage, selectedId],
  );

  const {
    documents,
    status: documentStatus,
    uploading,
    uploadProgress,
    error: documentError,
    upload: uploadDocument,
    remove: removeDocument,
    refresh: reloadDocuments,
    dismissError: dismissDocumentError,
    notices: documentNotices,
    dismissNotice: dismissDocumentNotice,
  } = useDocuments(onLogout);

  // The documents to choose from. One that is ticked stays ticked in any space.
  const listedDocuments = active ? documents.filter((d) => d.spaceId === active) : documents;

  // The documents the user ticked. Only ready documents count, so a document
  // that was deleted or is not ready is dropped here without extra bookkeeping.
  const [pickedDocIds, setPickedDocIds] = useState<readonly string[]>([]);

  const selectedDocIds = useMemo(() => {
    const ready = new Set(
      documents.filter((d) => d.status === "ready").map((d) => d.id),
    );
    return pickedDocIds.filter((id) => ready.has(id));
  }, [documents, pickedDocIds]);

  const toggleDocument = useCallback((id: string) => {
    setPickedDocIds((current) =>
      current.includes(id)
        ? current.filter((x) => x !== id)
        : [...current, id],
    );
  }, []);

  // The documents each question was sent with, so retry, edit and regenerate
  // use the same ones after the chat box has been cleared. Kept until a reload.
  const messageDocsRef = useRef(new Map<string, readonly string[]>());

  const [draft, setDraft] = useState("");

  // ---- Web search ----------------------------------------------------
  // Off unless switched on, and off means off for retries too. "always"
  // applies to one question only.
  const [webMode, setWebMode] = useState<WebChoice>("off");

  // ---- Documents in the chat box -------------------------------------
  const [docsOpen, setDocsOpen] = useState(false);
  const [dragging, setDragging] = useState(false);
  const composerRef = useRef<HTMLDivElement>(null);
  const attachInputRef = useRef<HTMLInputElement>(null);

  // Esc or a click outside the chat box closes the documents popover
  useEffect(() => {
    if (!docsOpen) return;

    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setDocsOpen(false);
    };

    const onPointer = (event: MouseEvent) => {
      if (
        composerRef.current &&
        !composerRef.current.contains(event.target as Node)
      ) {
        setDocsOpen(false);
      }
    };

    document.addEventListener("keydown", onKey);
    document.addEventListener("mousedown", onPointer);

    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("mousedown", onPointer);
    };
  }, [docsOpen]);

  const attachFiles = (files: FileList | null | undefined) => {
    const file = files?.[0];
    if (file) void uploadDocument(file, chatSpace?.id ?? null);
  };

  // Which chats are waiting for an answer.
  // Several chats can wait at the same time.
  const [sendingIds, setSendingIds] = useState<ReadonlySet<string>>(new Set());
  const [apiError, setApiError] = useState(false);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const menu = useSideMenu(sidebarOpen, () => setSidebarOpen(false));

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

  useEffect(() => {
    let active = true;
    let again = 0;

    const check = () => {
      getHealth()
        .then(() => {
          if (active) setApiError(false);
        })
        .catch(() => {
          if (!active) return;

          setApiError(true);
          again = window.setTimeout(check, 10_000);
        });
    };

    check();

    return () => {
      active = false;
      window.clearTimeout(again);
    };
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
      removeMessage,
      selectedDocIds,
      send,
      updateMessage,
      webMode,
    ],
  );

  const [memoryOpen, setMemoryOpen] = useState(false);
  const [privacyOpen, setPrivacyOpen] = useState(false);
  const closeMemory = useCallback(() => setMemoryOpen(false), []);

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
    [messages, onLogout, selectedId, showMemoryNotice, updateMessage],
  );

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
      sendExistingMessage,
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

  // ---- Pieces of the chat box (attachments and buttons) ----------------
  const attachedDocs = selectedDocIds.flatMap((id) => {
    const found = documents.find((item) => item.id === id);
    return found ? [found] : [];
  });

  const busyDocs = listedDocuments.filter((item) => isBusy(item.status));
  const showDocError = Boolean(documentError) && !docsOpen;

  const attachmentBar =
    attachedDocs.length > 0 ||
    busyDocs.length > 0 ||
    uploading ||
    showDocError ? (
      <div className="doc-chips" aria-label="Attached documents">
        {uploading && (
          <span className="doc-chip is-busy">
            <span className="doc-spinner" aria-hidden="true" />
            <span className="doc-chip-name">
              {uploadProgress != null && uploadProgress > 0 && uploadProgress < 1
                ? "Uploading " + Math.round(uploadProgress * 100) + "%"
                : "Uploading…"}
            </span>
          </span>
        )}

        {busyDocs.map((item) => (
          <span className="doc-chip is-busy" key={item.id} title={item.filename}>
            <span className="doc-spinner" aria-hidden="true" />
            <span className="doc-chip-name">{item.filename}</span>
            <span className="doc-chip-state">{STATUS_LABELS[item.status]}</span>
          </span>
        ))}

        {attachedDocs.map((item) => (
          <span className="doc-chip" key={item.id} title={item.filename}>
            <FileIcon />
            <span className="doc-chip-name">{item.filename}</span>
            <button
              type="button"
              aria-label={"Stop asking about " + item.filename}
              onClick={() => toggleDocument(item.id)}
            >
              <CloseIcon />
            </button>
          </span>
        ))}

        {showDocError && (
          <span className="doc-chip is-error" role="alert">
            <span className="doc-chip-name">{documentError}</span>
            <button
              type="button"
              aria-label="Dismiss"
              onClick={dismissDocumentError}
            >
              <CloseIcon />
            </button>
          </span>
        )}
      </div>
    ) : null;

  const composerTools = (
    <>
      <input
        ref={attachInputRef}
        id="composer-file-input"
        className="sr-only"
        type="file"
        aria-label="Attach a file"
        accept={ACCEPTED_EXTENSIONS.join(",")}
        tabIndex={-1}
        onChange={(event) => {
          const files = event.target.files;
          attachFiles(files);
          event.target.value = "";
        }}
      />

      <button
        type="button"
        className="composer-tool"
        disabled={uploading}
        aria-label="Attach a document"
        title="Attach a document or picture (PDF, DOCX, TXT, MD, PNG, JPG, WEBP)"
        onClick={() => attachInputRef.current?.click()}
      >
        <PaperclipIcon />
      </button>

      <button
        type="button"
        className={"composer-tool composer-tool--text" + (docsOpen ? " is-active" : "")}
        aria-expanded={docsOpen}
        onClick={() => setDocsOpen((open) => !open)}
      >
        Documents
        {selectedDocIds.length > 0 && (
          <span className="composer-badge">{selectedDocIds.length}</span>
        )}
      </button>

      <WebSearchSwitch value={webMode} onChange={setWebMode} />
    </>
  );

  // The list may change while the server is deleting, so the newest version of
  // deleteConversation is the one to call afterwards.
  const deleteFromListRef = useRef(deleteConversation);

  useEffect(() => {
    deleteFromListRef.current = deleteConversation;
  }, [deleteConversation]);

  const handleDelete = async (id: string) => {
    const confirmed = await ask({
      title: "Delete this chat permanently?",
      text:
        "Its messages are erased and the AI will no longer remember them. " +
        "This cannot be undone. Replies in other chats that already repeated " +
        "the information are not changed.",
      action: "Delete",
      danger: true,
    });

    if (!confirmed) return;

    cancel(id);

    deleteChat(id)
      .then(() => {
        removeChat(id);
        deleteFromListRef.current(id);
        showMemoryNotice("success", "Chat deleted.");
      })
      .catch((error: unknown) => {
        if (error instanceof UnauthorizedError) {
          onLogout();
          return;
        }

        showMemoryNotice("error", "Could not delete the chat. Please try again.");
      });
  };

  // Start a new chat from a summary of this long one, and open it. A failure
  // goes back to the banner, which shows it; a lost login logs out.
  const handleContinue = async () => {
    try {
      addContinuedConversation(selectedId, await continueConversation(selectedId));
      setSidebarOpen(false);
    } catch (error) {
      if (error instanceof UnauthorizedError) {
        onLogout();
        return;
      }

      throw error;
    }
  };

  const handleSelect = (id: string) => {
    selectConversation(id);
    setSidebarOpen(false);
  };

  // An empty chat greets with a heading of its own
  const ChatTitle = messages.length > 0 ? "h1" : "strong";

  return (
    <main className="chat-app">
      <button
        type="button"
        className={"mobile-scrim " + (sidebarOpen ? "is-visible" : "")}
        aria-label="Close conversations menu"
        onClick={() => setSidebarOpen(false)}
        tabIndex={sidebarOpen ? 0 : -1}
      />

      <div ref={menu} className={"sidebar-shell " + (sidebarOpen ? "is-open" : "")}>
        <Sidebar
          conversations={conversations}
          selectedId={selectedId}
          displayName={identity.displayName}
          locked={false}
          answering={sendingIds.size > 0}
          status={listStatus}
          hasMore={hasMore}
          loadingMore={loadingMore}
          onLoadMore={() => void loadMore()}
          onReload={retryConversations}
          onNew={() => {
            // An empty chat is already a new chat.
            if (messages.length > 0) {
              createConversation();
            }

            setSidebarOpen(false);
          }}
          onSelect={handleSelect}
          onDelete={(id) => void handleDelete(id)}
          onMoved={setConversationSpace}
          onMoveError={(message) => showMemoryNotice("error", message)}
          onLogout={onLogout}
          onOpenMemory={() => {
            setMemoryOpen(true);
            setSidebarOpen(false);
          }}
        />
      </div>

      {privacyOpen && <PrivacyNote onClose={() => setPrivacyOpen(false)} />}

      {memoryOpen && (
        <MemoryPanel
          onClose={closeMemory}
          onChanged={setExchangeForgotten}
          onAuthError={onLogout}
        />
      )}

      <section className="chat-main" aria-label="Chat workspace" inert={sidebarOpen}>
        <header className="chat-topbar">
          <button
            type="button"
            className="mobile-menu-button"
            aria-label="Open conversations"
            onClick={() => setSidebarOpen(true)}
          >
            <MenuIcon />
          </button>

          <div className="topbar-title">
            {chatSpace && <span className="topbar-kicker">Space: {chatSpace.name}</span>}

            <ChatTitle>
              {conversations.find(
                (conversation) => conversation.id === selectedId,
              )?.title ?? "My Chat"}
            </ChatTitle>
          </div>

          <div className="topbar-actions">
            <ConnectionStatus status={status} />
            <ThemeToggle />
          </div>
        </header>

        {apiError && (
          <ErrorBanner>
            InfoMate cannot be reached right now. Check your internet
            connection; this page keeps trying.
          </ErrorBanner>
        )}

        {status === "offline" && (
          <ErrorBanner>
            Chat is offline. Reconnecting automatically…
          </ErrorBanner>
        )}

        {cooldownSeconds > 0 && (
          <ErrorBanner>
            {`You are sending messages too quickly. You can send again in ${cooldownSeconds}s.`}
          </ErrorBanner>
        )}

        <Toasts
          notices={[...documentNotices, ...memoryNotices]}
          onDismiss={dismissNotice}
        />

        <ContinuedFromLink
          continuedFrom={selectedConversation?.continuedFrom}
          title={
            conversations.find((c) => c.id === selectedConversation?.continuedFrom)
              ?.title
          }
          onOpen={handleSelect}
        />

        {!selectedIsLocal && (
          <ContinueBanner
            conversationId={selectedId}
            messageCount={messages.length}
            continuedTo={selectedConversation?.continuedTo}
            onContinue={handleContinue}
            onOpen={handleSelect}
          />
        )}

        <MessageList
          key={selectedId}
          displayName={identity.displayName}
          messages={messages}
          isSending={isSending}
          historyStatus={historyStatus}
          hasEarlier={hasEarlier}
          loadingEarlier={loadingEarlier}
          onLoadEarlier={() => void loadEarlier()}
          onReload={retryMessages}
          onRetry={handleRetry}
          onEdit={handleEdit}
          onRegenerate={handleRegenerate}
          // Offered only while web search is switched on
          onSearchWeb={webMode === "off" ? undefined : handleSearchWeb}
          onForget={(id, forgotten) => void handleForget(id, forgotten)}
          onProposalResolved={handleProposalResolved}
          onBudgetTick={handleBudgetTick}
          onAuthError={onLogout}
          actionsDisabled={isSending || cooldownSeconds > 0}
          onPrompt={(prompt) => {
            setDraft(prompt);
            setSidebarOpen(false);

            window.setTimeout(
              () => document.getElementById("chat-message-input")?.focus(),
              0,
            );
          }}
        />

        <footer className="composer-area">
          <div
            ref={composerRef}
            className={"composer-wrap" + (dragging ? " is-dragging" : "")}
            onDragOver={(event) => {
              if (event.dataTransfer.types.includes("Files")) {
                event.preventDefault();
                setDragging(true);
              }
            }}
            onDragLeave={(event) => {
              if (!event.currentTarget.contains(event.relatedTarget as Node)) {
                setDragging(false);
              }
            }}
            onDrop={(event) => {
              event.preventDefault();
              setDragging(false);
              attachFiles(event.dataTransfer.files);
            }}
          >
            {docsOpen && (
              <div className="doc-popover">
                <DocumentPanel
                  documents={listedDocuments}
                  status={documentStatus}
                  selectedIds={selectedDocIds}
                  uploading={uploading}
                  error={documentError}
                  onToggle={toggleDocument}
                  onUpload={(file) => void uploadDocument(file, chatSpace?.id ?? null)}
                  onRemove={(id) => void removeDocument(id)}
                  onDismissError={dismissDocumentError}
                  onReload={() => void reloadDocuments()}
                  onClose={() => setDocsOpen(false)}
                />
              </div>
            )}

            {dragging && (
              <div className="doc-drop" aria-hidden="true">
                Drop a file to upload it
              </div>
            )}

            <ChatInput
              value={draft}
              onChange={setDraft}
              onSend={() => handleSend()}
              onStop={() => cancel(selectedId)}
              sending={isSending}
              header={attachmentBar}
              tools={composerTools}
            />
          </div>

          <p className="composer-disclaimer">
            AI can make mistakes. Nobody monitors chats for emergencies.{" "}
            <button type="button" className="doc-link" onClick={() => setPrivacyOpen(true)}>
              How your messages are used
            </button>
          </p>
        </footer>
      </section>
    </main>
  );
}