import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { DocumentInfo } from "../types";
import {
  NotFoundError,
  UnauthorizedError,
  deleteDocument,
  getDocuments,
  uploadDocument,
} from "../api";
import { isBusy } from "../components/documentStatus";
import { checkFile } from "../services/documentLimits";

export type DocumentListStatus = "loading" | "ready" | "error";

// A short message shown as a toast (see components/toasts.tsx)
export type Notice = {
  id: number;
  kind: "success" | "info" | "error";
  message: string;
};

// Never keep more than this many toasts on screen
const MAX_NOTICES = 4;

// How often the list is refreshed while something is still being processed
export const POLL_INTERVAL_MS = 2000;

// New documents on top
function newestFirst(list: DocumentInfo[]): DocumentInfo[] {
  return [...list].sort((a, b) => b.createdAt.localeCompare(a.createdAt));
}

export function useDocuments(onAuthError?: () => void) {
  const [allDocuments, setDocuments] = useState<DocumentInfo[]>([]);
  // Deleted, or being deleted: hidden at once, because the server takes a few
  // seconds. Also hides it from a refresh that was already on its way.
  const [removed, setRemoved] = useState<ReadonlySet<string>>(new Set<string>());
  const documents = useMemo(
    () => allDocuments.filter((d) => !removed.has(d.id)),
    [allDocuments, removed],
  );
  const [status, setStatus] = useState<DocumentListStatus>("loading");
  const [uploading, setUploading] = useState(false);
  // 0 to 1 while the file goes out, null when nothing is being sent
  const [uploadProgress, setUploadProgress] = useState<number | null>(null);
  const [uploadName, setUploadName] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notices, setNotices] = useState<Notice[]>([]);

  // The status each document had the last time we saw it. A toast is shown
  // when a document we saw BUSY is now ready or failed, never for one that
  // was already finished when the list first loaded.
  const lastStatus = useRef(new Map<string, string>());
  const nextNoticeId = useRef(1);

  const onAuthErrorRef = useRef(onAuthError);
  const refreshing = useRef(false);

  useEffect(() => {
    onAuthErrorRef.current = onAuthError;
  }, [onAuthError]);

  const notify = useCallback((kind: Notice["kind"], message: string) => {
    const id = nextNoticeId.current++;
    setNotices((current) => [...current, { id, kind, message }].slice(-MAX_NOTICES));
  }, []);

  // Compares a fresh list with what we saw before and announces the changes
  const announceFinished = useCallback(
    (list: DocumentInfo[]) => {
      for (const document of list) {
        const before = lastStatus.current.get(document.id);

        if (before && isBusy(before)) {
          if (document.status === "ready") {
            notify(
              "success",
              `"${document.filename}" was uploaded and is ready for questions.`,
            );
          } else if (document.status === "failed") {
            notify("error", `"${document.filename}" could not be processed.`);
          }
        }

        lastStatus.current.set(document.id, document.status);
      }
    },
    [notify],
  );

  // Every call may find out the session ended
  const handleFailure = useCallback((failure: unknown): boolean => {
    if (failure instanceof UnauthorizedError) {
      onAuthErrorRef.current?.();
      return true;
    }
    return false;
  }, []);

  // Loads the list. A refresh that is still running is not started twice.
  const refresh = useCallback((): Promise<void> => {
    if (refreshing.current) return Promise.resolve();
    refreshing.current = true;

    return getDocuments()
      .then((list) => {
        announceFinished(list);
        setDocuments(newestFirst(list));
        setStatus("ready");
      })
      .catch((failure: unknown) => {
        handleFailure(failure);
        // A failed refresh keeps the list we already have
        setStatus((current) => (current === "ready" ? current : "error"));
      })
      .finally(() => {
        refreshing.current = false;
      });
  }, [handleFailure, announceFinished]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  // Poll only while something is pending or processing, then stop
  const shouldPoll = documents.some((document) => isBusy(document.status));

  useEffect(() => {
    if (!shouldPoll) return;

    const timer = window.setInterval(() => void refresh(), POLL_INTERVAL_MS);
    return () => window.clearInterval(timer);
  }, [shouldPoll, refresh]);

  const unhide = useCallback((id: string) => {
    setRemoved((current) => new Set([...current].filter((x) => x !== id)));
  }, []);

  // Gives the new document's id, or null when the file was not sent. The file goes into `spaceId`; one that is
  // already in the library stays where it was.
  const upload = useCallback(
    async (file: File, spaceId: string | null = null): Promise<string | null> => {
      const used = documents.reduce((sum, d) => sum + (d.sizeBytes ?? 0), 0);
      const problem = checkFile(file, used);

      if (problem) {
        setError(problem);
        return null;
      }

      setError(null);
      setUploading(true);
      setUploadProgress(0);
      setUploadName(file.name);

      try {
        const created = await (spaceId ? uploadDocument(file, setUploadProgress, spaceId) : uploadDocument(file, setUploadProgress));
        lastStatus.current.set(created.id, created.status);
        unhide(created.id);

        // The same file twice gives back the same id: replace, never duplicate
        setDocuments((current) =>
          newestFirst([{ sizeBytes: file.size, ...created }, ...current.filter((d) => d.id !== created.id)]),
        );
        if (spaceId && (created.spaceId ?? null) !== spaceId) {
          setError(`"${created.filename}" is already in your library, outside this space. Choose All spaces to find and move it.`);
        }
        return created.id;
      } catch (failure) {
        if (!handleFailure(failure)) {
          setError(
            failure instanceof Error
              ? failure.message
              : "The upload failed. Please try again.",
          );
        }
        return null;
      } finally {
        setUploading(false);
        setUploadProgress(null);
        setUploadName(null);
      }
    },
    [documents, handleFailure, unhide],
  );

  const remove = useCallback(
    async (id: string) => {
      setError(null);
      setRemoved((current) => new Set(current).add(id));
      lastStatus.current.delete(id);

      try {
        await deleteDocument(id);
      } catch (failure) {
        // "Not found" means it is already gone: that is what we wanted
        if (!(failure instanceof NotFoundError)) {
          unhide(id); // it is still there: show it again
          if (!handleFailure(failure)) {
            setError(
              failure instanceof Error
                ? failure.message
                : "The document could not be deleted.",
            );
          }
          return;
        }
      }

      setDocuments((current) => current.filter((d) => d.id !== id));
    },
    [handleFailure, unhide],
  );

  // The document was moved to another space (MoveToSpace.tsx did the work)
  const setSpace = useCallback((id: string, spaceId: string | null) => {
    setDocuments((current) => current.map((d) => (d.id === id ? { ...d, spaceId } : d)));
  }, []);

  const dismissError = useCallback(() => setError(null), []);

  const dismissNotice = useCallback(
    (id: number) => setNotices((current) => current.filter((n) => n.id !== id)),
    [],
  );

  return {
    documents,
    status,
    uploading,
    uploadProgress,
    uploadName,
    error,
    notices,
    upload,
    remove,
    setSpace,
    refresh,
    dismissError,
    dismissNotice,
  };
}