import { createContext, useContext, useEffect, useRef, useState, type ComponentPropsWithoutRef } from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import { Link } from "react-router-dom";
import type { BudgetCardData, BudgetTickResult, ChatMessage, RetrievedMessage } from "../types";
import { Citation } from "./Citation";
import { ContextPanel } from "./ContextPanel";
import { BudgetCard } from "./BudgetCard";
import { FactApproval } from "./FactApproval";
import { LogoIcon, FileIcon } from "./Icons";
import { ImageAttachment } from "./ImageAttachment";
import { pictureType } from "./pictureType";
import { WebSources } from "./WebSourceList";
import { webSources } from "./webSources";
import {
  documentSources,
  hasOldStyleCitations,
  readableCitations,
  remarkCitations,
} from "./citations";

// "report.final.PDF" -> "PDF"; a name without an extension -> "Document"
function fileType(filename: string): string {
  const dot = filename.lastIndexOf(".");
  const extension = dot > 0 ? filename.slice(dot + 1) : "";
  return extension && extension.length <= 5 ? extension.toUpperCase() : "Document";
}

function formatTime(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit" }).format(date);
}

const iconProps = {
  viewBox: "0 0 24 24",
  fill: "none",
  stroke: "currentColor",
  strokeWidth: 2,
  strokeLinecap: "round",
  strokeLinejoin: "round",
  "aria-hidden": true,
} as const;

const CopyIcon = () => (
  <svg {...iconProps}><rect x="9" y="9" width="11" height="11" rx="2" /><path d="M5 15V6a2 2 0 0 1 2-2h9" /></svg>
);
const CheckIcon = () => (
  <svg {...iconProps}><path d="M5 12.5l4.5 4.5L19 7.5" /></svg>
);
const EditIcon = () => (
  <svg {...iconProps}><path d="M4 20h4L19 9a2.8 2.8 0 0 0-4-4L4 16v4z" /></svg>
);
const RegenerateIcon = () => (
  <svg {...iconProps}><path d="M20 12a8 8 0 1 1-2.6-5.9" /><path d="M20 4v5h-5" /></svg>
);

const ForgetIcon = () => (
  <svg {...iconProps}><path d="M3 3l18 18" /><path d="M10.6 5.1A10 10 0 0 1 12 5c6 0 9.5 7 9.5 7a16 16 0 0 1-3 3.8M6.2 6.6A16 16 0 0 0 2.500 12S6 19 12 19a9.500 9.500 0 0 0 4-.9" /></svg>
);

// navigator.clipboard only exists on https pages, so there is a fallback
async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    try {
      const area = document.createElement("textarea");
      area.value = text;
      area.setAttribute("readonly", "");
      area.style.position = "fixed";
      area.style.opacity = "0";
      document.body.appendChild(area);
      area.select();
      const ok = document.execCommand("copy");
      document.body.removeChild(area);
      return ok;
    } catch {
      return false;
    }
  }
}

function CopyButton({ text }: { text: string }) {
  const [state, setState] = useState<"idle" | "copied" | "failed">("idle");
  const timerRef = useRef<number | undefined>(undefined);

  useEffect(() => () => window.clearTimeout(timerRef.current), []);

  const handleCopy = async () => {
    const ok = await copyText(text);
    setState(ok ? "copied" : "failed");
    window.clearTimeout(timerRef.current);
    timerRef.current = window.setTimeout(() => setState("idle"), 1500);
  };

  return (
    <button
      type="button"
      className="action-button"
      onClick={() => void handleCopy()}
      aria-label="Copy message"
      title="Copy message"
    >
      {state === "copied" ? <CheckIcon /> : <CopyIcon />}
      <span>{state === "copied" ? "Copied" : state === "failed" ? "Failed" : "Copy"}</span>
    </button>
  );
}

// The excerpts the shown answer may cite. A context, so the Markdown
// components below never change and an open popover survives a re-render.
const SourcesContext = createContext<RetrievedMessage[]>([]);

// <cite> elements are only made by remarkCitations: raw HTML in an answer is
// never rendered
function CitationElement(props: ComponentPropsWithoutRef<"cite">) {
  const data = props as { "data-cite"?: string; "data-shown"?: string; "data-claim"?: string };
  const sources = useContext(SourcesContext);
  const number = Number(data["data-cite"]);
  const source = sources[number - 1]?.payload;

  if (!source) return null;

  return <Citation number={Number(data["data-shown"])} claim={data["data-claim"] ?? ""} source={source} />;
}

// Model output is untrusted. The browser loads an image on its own, with no
// click, so an image address can carry private text out. Images are never
// rendered, and a link is shown as plain text plus its real address, so the
// user sees where it goes and nothing is loaded or clickable.
const SAFE_MARKDOWN_COMPONENTS: Components = {
  cite: CitationElement,
  img: ({ alt }) => <span>{alt ? `[image: ${alt}]` : "[image removed]"}</span>,
  a: ({ href, children }) => {
    // A bare URL (autolinked by remark-gfm) already shows its own address
    const showsAddress = typeof children === "string" && children === href;
    return (
      <span>
        {children}
        {href && !showsAddress ? ` (${href})` : ""}
      </span>
    );
  },
};

export function MessageBubble({
  message,
  onRetry,
  onEdit,
  onRegenerate,
  onSearchWeb,
  actionsDisabled,
  canRegenerate,
  isLast = false,
  onForget,
  onProposalResolved,
  onAuthError,
  liveLists,
  onBudgetTick,
}: {
  message: ChatMessage;
  onRetry: (id: string) => void;
  onEdit: (id: string, text: string) => boolean; // true = accepted, editor closes
  onRegenerate: (id: string) => void;
  onSearchWeb?: (id: string) => void; // a new answer, searching the web
  actionsDisabled: boolean;
  canRegenerate: boolean;
  isLast?: boolean; // the newest message in the chat
  onForget?: (id: string, forgotten: boolean) => void;
  onProposalResolved?: (id: string, remembered: string[], journaled: number, recorded: number, listId?: string, cards?: BudgetCardData[]) => void;
  onAuthError?: () => void;
  liveLists?: ReadonlySet<string>; // lists whose newest budget card in the chat is on this message
  onBudgetTick?: (recordId: string, done: boolean, amount?: string) => Promise<BudgetTickResult>;
}) {
  const isUser = message.role === "user";
  const sources = documentSources(message.context);
  const web = isUser ? [] : webSources(message.content, message.context);
  // Something went wrong: sending failed, or the question never got an answer
  const canRetry =
    isUser && !message.forgotten &&
    (message.status === "failed" || (isLast && message.status !== "pending"));
  // Only a message the server has saved can be forgotten
  const canForget =
    isUser && onForget && message.status !== "pending" && message.status !== "failed";

  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");
  const editRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    const element = editRef.current;
    if (editing && element) {
      element.focus();
      element.setSelectionRange(element.value.length, element.value.length);
    }
  }, [editing]);

  const startEdit = () => {
    setDraft(message.content);
    setEditing(true);
  };

  const saveEdit = () => {
    const text = draft.trim();

    if (!text || actionsDisabled) return;

    if (text === message.content.trim()) {
      setEditing(false); // nothing changed
      return;
    }

    if (onEdit(message.id, text)) setEditing(false);
  };

  return (
    <article className={"message-row " + (isUser ? "message-row--user" : "message-row--assistant")}>
      {!isUser && <div className="assistant-avatar" aria-hidden="true"><LogoIcon /></div>}
      <div className={"message-stack" + (editing ? " message-stack--editing" : "")}>
        {editing ? (
          <div className="edit-box">
            <textarea name="edit-message"
              ref={editRef}
              value={draft}
              maxLength={4000}
              rows={Math.min(8, Math.max(2, draft.split("\n").length))}
              aria-label="Edit your message"
              onChange={(event) => setDraft(event.target.value.slice(0, 4000))}
              onKeyDown={(event) => {
                if (event.key === "Escape") setEditing(false);
                if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
                  event.preventDefault();
                  saveEdit();
                }
              }}
            />
            <div className="edit-actions">
              <button type="button" className="edit-cancel" onClick={() => setEditing(false)}>Cancel</button>
              <button type="button" className="edit-save" onClick={saveEdit} disabled={!draft.trim() || actionsDisabled}>
                Save &amp; send
              </button>
            </div>
          </div>
        ) : (
          <>
          {isUser && message.attachments && message.attachments.length > 0 && (
            <ul className="message-attachments" aria-label="Attached documents">
              {message.attachments.map((item) => {
                const chip = (
                  <li key={item.document_id} className="attachment-chip" title={item.filename}>
                    <span className="attachment-icon" aria-hidden="true">
                      <FileIcon />
                    </span>
                    <span className="attachment-text">
                      <span className="attachment-name">{item.filename}</span>
                      <span className="attachment-type">{fileType(item.filename)}</span>
                    </span>
                  </li>
                );
                const picture = pictureType(item.filename);

                return picture ? (
                  <ImageAttachment key={item.document_id} documentId={item.document_id}
                    filename={item.filename} type={picture} fallback={chip} />
                ) : (
                  chip
                );
              })}
            </ul>
          )}
          <div className={"message-bubble " + (isUser ? "message-bubble--user" : "message-bubble--assistant")}>
            {isUser ? (
              <p className="plain-message">{message.content}</p>
            ) : (
              <div className="markdown-content">
                <SourcesContext.Provider value={sources}>
                  <ReactMarkdown
                    remarkPlugins={[remarkGfm, [remarkCitations, sources.length]]}
                    components={SAFE_MARKDOWN_COMPONENTS}
                  >
                    {message.content}
                  </ReactMarkdown>
                </SourcesContext.Provider>
              </div>
            )}
            {message.forgotten && (
              <p className="forgotten-note">Forgotten: the AI no longer uses this.</p>
            )}
            {!isUser && message.remembered && message.remembered.length > 0 && (
              <p className="remembered-note" title="See and change these in Memory → Facts">
                Remembered: {message.remembered.join(" · ")}
              </p>
            )}
            {!isUser && !!message.journaled && (
              <p className="remembered-note">
                {message.journaled === 1 ? "Saved to your journal" : `${message.journaled} entries saved to your journal`}
                {" · "}<Link to="/journal">Open journal</Link>
              </p>
            )}
            {!isUser && !!message.recorded && (
              <p className="remembered-note">
                {message.recorded === 1 ? "Record saved" : `${message.recorded} records saved`}
                {" · "}<Link to={message.recordedList ? "/expenses?list=" + encodeURIComponent(message.recordedList) : "/expenses"}>
                  Open Tracker
                </Link>
              </p>
            )}
            <div className="message-meta">
              <time dateTime={message.createdAt}>{formatTime(message.createdAt)}</time>
              {isUser && message.status === "pending" && <span>Sending</span>}
              {isUser && message.status === "sent" && <span>Sent</span>}
              {isUser && message.status === "failed" && <span className="failed-label">Not sent</span>}
            </div>
          </div>
          </>
        )}
        {isUser && message.status === "failed" && !editing && (
          <div className="message-error">
            <span>{message.error || "This message could not be sent."}</span>
          </div>
        )}

        {isUser && !editing && (
          <div className={"message-actions" + (canRetry ? " message-actions--visible" : "")}>
            <CopyButton
              text={isUser ? message.content : readableCitations(message.content, documentSources(message.context).length)}
            />
            {/* Editing sends it again, so a forgotten message is remembered first */}
            {!message.forgotten && (
              <button
                type="button"
                className="action-button"
                onClick={startEdit}
                disabled={actionsDisabled}
                aria-label="Edit message"
                title="Edit message"
              >
                <EditIcon /><span>Edit</span>
              </button>
            )}
            {canForget && (
              <button
                type="button"
                className="action-button"
                onClick={() => onForget(message.id, !message.forgotten)}
                disabled={actionsDisabled}
                aria-label={message.forgotten ? "Remember message" : "Forget message"}
                title={message.forgotten ? "Let the AI use this again" : "Make the AI forget this and its reply"}
              >
                <ForgetIcon /><span>{message.forgotten ? "Remember" : "Forget"}</span>
              </button>
            )}
            {canRetry && (
              <button
                type="button"
                className="action-button"
                onClick={() => onRetry(message.id)}
                disabled={actionsDisabled}
                aria-label="Retry message"
                title="Retry message"
              >
                <RegenerateIcon /><span>Retry</span>
              </button>
            )}
          </div>
        )}

        {!isUser && !editing && <WebSources items={web} />}

        {!isUser && message.cards?.map((card) => (
          <BudgetCard
            key={card.list_id}
            card={card}
            live={liveLists?.has(card.list_id) ?? false}
            onTick={onBudgetTick}
            onAuthError={onAuthError}
          />
        ))}

        {!isUser && message.proposal && onProposalResolved && (
          <FactApproval
            proposal={message.proposal}
            onResolved={(remembered, journaled, recorded, listId, cards) =>
              onProposalResolved(message.id, remembered, journaled, recorded, listId, ...(cards ? [cards] as const : []))}
            onAuthError={onAuthError}
          />
        )}
        {!isUser && canRegenerate && !message.forgotten && (
          <div className="message-actions">
            <button
              type="button"
              className="action-button"
              onClick={() => onRegenerate(message.id)}
              disabled={actionsDisabled}
              aria-label="Regenerate response"
              title="Regenerate response"
            >
              <RegenerateIcon /><span>Regenerate</span>
            </button>
            {onSearchWeb && web.length === 0 && (
              <button
                type="button"
                className="action-button"
                onClick={() => onSearchWeb(message.id)}
                disabled={actionsDisabled}
                aria-label="Search the web"
                title="Answer again, searching the web"
              >
                <span>Search the web</span>
              </button>
            )}
          </div>
        )}

        {/* Only old answers: they name files in the text and have no markers */}
        {!isUser && hasOldStyleCitations(message.content) && <ContextPanel items={message.context ?? []} />}
      </div>
      {isUser && <div className="user-avatar" aria-hidden="true">You</div>}
    </article>
  );
}