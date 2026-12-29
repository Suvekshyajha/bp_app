import { flushSync } from "react-dom";
import { useCallback, useEffect, useRef, useState } from "react";
import { ask } from "../services/confirm";
import { useLocation, useNavigate, useParams } from "react-router-dom";
import type { BudgetCardData, ReminderResult, BudgetTickResult, FactProposal, Identity } from "../types";
import {
  UnauthorizedError,
  continueConversation,
  deleteChat,
  tickBudgetItem,
} from "../api";
import { mergeCard, mergeCards } from "../components/budgetCards";
import { useChatSocket } from "../hooks/useChatSocket";
import { useChatAddress } from "../hooks/useChatAddress";
import { useChosenDocuments } from "../hooks/useChosenDocuments";
import { useConversations } from "../hooks/useConversations";
import { useForgetting } from "../hooks/useForgetting";
import { useHealth } from "../hooks/useHealth";
import { useQuestions } from "../hooks/useQuestions";
import { useSendMessage } from "../hooks/useSendMessage";
import { useKept } from "../hooks/useMenuLayout";
import { useSideMenu } from "../hooks/useSideMenu";
import { useSpace } from "../hooks/useSpace";
import { useChatMessages } from "../hooks/useChatMessages";
import { useDocuments } from "../hooks/useDocuments";
import { Sidebar } from "../components/Sidebar";
import { ConnectionStatus } from "../components/ConnectionStatus";
import { ErrorBanner } from "../components/ErrorBanner";
import { VerifyBanner } from "../components/VerifyBanner";
import { MessageList } from "../components/MessageList";
import { ChatInput } from "../components/ChatInput";
import { AttachmentBar, ComposerTools } from "../components/ComposerParts";
import type { WebChoice } from "../components/webMode";
import { ContinueBanner } from "../components/ContinueBanner";
import { ContinuedFromLink } from "../components/ContinuedFromLink";
import { DocumentPanel } from "../components/DocumentPanel";
import { usePageTitle } from "../hooks/usePageTitle";
import { Toasts } from "../components/toasts";
import { PrivacyNote } from "../components/PrivacyNote";
import { MemoryPanel } from "../components/MemoryPanel";
import { ReminderBell } from "../components/ReminderBell";
import { ThemeToggle } from "../components/ThemeToggle";
import { ColumnIcon, MenuIcon } from "../components/Icons";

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
      cards?: BudgetCardData[], reminder?: ReminderResult,
    ) => {
      updateMessage(selectedId, messageId, (message) => ({
        ...message,
        proposal: undefined,
        remembered: remembered.length > 0 ? remembered : undefined,
        journaled: journaled > 0 ? journaled : undefined,
        recorded: recorded > 0 ? recorded : undefined,
        recordedList: listId,
        reminder,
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

  const {
    listedDocuments, selectedDocIds, setPickedDocIds, toggleDocument, messageDocsRef, docsOpen, setDocsOpen, composerRef,
  } = useChosenDocuments(documents, active);

  const [draft, setDraft] = useState("");

  // ---- Web search ----------------------------------------------------
  // Off unless switched on, and off means off for retries too. "always"
  // applies to one question only.
  const [webMode, setWebMode] = useState<WebChoice>("off");

  // ---- Documents in the chat box -------------------------------------
  const [dragging, setDragging] = useState(false);

  const attachFiles = (files: FileList | null | undefined) => {
    const file = files?.[0];
    if (file) void uploadDocument(file, chatSpace?.id ?? null);
  };

  const [sidebarOpen, setSidebarOpen] = useState(false);
  const menu = useSideMenu(sidebarOpen, () => setSidebarOpen(false));
  const [chatsHidden, setChatsHidden] = useKept("chatsHidden");
  // The button that was pressed goes away with its side, so the focus moves to the one that undoes it
  const foldChats = (hide: boolean) => {
    flushSync(() => setChatsHidden(hide));
    document.querySelector<HTMLElement>(hide ? ".show-chats" : ".fold-button")?.focus();
  };

  const apiError = useHealth();
  const { sendingRef, sendingIds, isSending, cooldownSeconds, sendExistingMessage } = useSendMessage({
    selectedId, conversations, selectedDocIds, messageDocsRef, webMode, setWebMode, send, markSynced,
    addMessage, updateMessage, removeMessage,
  });

  const { memoryNotices, showMemoryNotice, dismissNotice, handleForget } = useForgetting({
    selectedId, sendingRef, messages, updateMessage, dismissDocumentNotice, onLogout,
  });

  const { handleSend, handleRetry, handleEdit, handleRegenerate, handleSearchWeb } = useQuestions({
    selectedId, draft, setDraft, documents, selectedDocIds, messageDocsRef, setPickedDocIds, setDocsOpen,
    handleForget, showMemoryNotice, touchConversation, sendingRef, cooldownSeconds, sendExistingMessage,
    messages, historyStatus, addMessage, updateMessage, removeAfter,
  });

  const [memoryOpen, setMemoryOpen] = useState(false);
  const [privacyOpen, setPrivacyOpen] = useState(false);
  const closeMemory = useCallback(() => setMemoryOpen(false), []);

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

      <div ref={menu} className={"sidebar-shell " + (sidebarOpen ? "is-open" : "") + (chatsHidden ? " is-folded" : "")}>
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
          onFold={() => foldChats(true)}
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
          {chatsHidden && (
            <button type="button" className="fold-button show-chats" aria-label="Show the chats" title="Show the chats" onClick={() => foldChats(false)}><ColumnIcon /></button>
          )}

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
            <ReminderBell onLogout={onLogout} />
            <ThemeToggle />
          </div>
        </header>

        <VerifyBanner />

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
              header={
                <AttachmentBar
                  documents={documents} listedDocuments={listedDocuments} selectedDocIds={selectedDocIds}
                  uploading={uploading} uploadProgress={uploadProgress} documentError={documentError} docsOpen={docsOpen}
                  toggleDocument={toggleDocument} dismissDocumentError={dismissDocumentError}
                />
              }
              tools={
                <ComposerTools
                  uploading={uploading} attachFiles={attachFiles} docsOpen={docsOpen} setDocsOpen={setDocsOpen}
                  chosen={selectedDocIds.length} webMode={webMode} setWebMode={setWebMode}
                />
              }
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