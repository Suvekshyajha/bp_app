import { useCallback, useEffect, useLayoutEffect, useMemo, useRef } from "react";
import { useSearchParams } from "react-router-dom";
import { isBusy } from "../components/documentStatus";
import { MAX_SELECTED_DOCUMENTS } from "../services/documentLimits";
import { useDocuments } from "./useDocuments";

const PARAM = "docs";

const READY = new Set(["ready", "completed"]);

const isReady = (status: string) => READY.has(status.toLowerCase());

// The documents of the Study page and which of them are ticked. The choice is kept in the address
// (/study?docs=id,id), so another page can link to it and a reload keeps it. An id in the address that is not
// a ready document of this user is not ticked; one that is still being prepared becomes ticked when it is ready,
// which is how a file uploaded here ticks itself.
export function useStudySources(onLogout?: () => void) {
  const { documents, status, uploading, uploadProgress, uploadName, error, upload: send, refresh, dismissError } =
    useDocuments(onLogout);
  const [params, setParams] = useSearchParams();
  const asked = params.get(PARAM) ?? "";

  const { chosen, waiting } = useMemo(() => {
    const ids = [...new Set(asked.split(",").filter(Boolean))];
    const statusOf = new Map(documents.map((d) => [d.id, d.status]));

    return {
      chosen: ids.filter((id) => isReady(statusOf.get(id) ?? "")).slice(0, MAX_SELECTED_DOCUMENTS),
      waiting: ids.filter((id) => isBusy(statusOf.get(id) ?? "")),
    };
  }, [asked, documents]);

  const write = useCallback(
    (ids: string[]) => {
      setParams(
        (current) => {
          const next = new URLSearchParams(current);
          if (ids.length) next.set(PARAM, ids.join(","));
          else next.delete(PARAM);
          return next;
        },
        { replace: true },
      );
    },
    [setParams],
  );

  // An upload ends later, when the choice may have changed: it reads the newest one
  const latest = useRef({ chosen, waiting, write });
  useLayoutEffect(() => {
    latest.current = { chosen, waiting, write };
  });

  // Changing the address after the user went to another page would bring them back here
  const here = useRef(false);
  useEffect(() => {
    here.current = true;
    return () => {
      here.current = false;
    };
  }, []);

  const full = chosen.length >= MAX_SELECTED_DOCUMENTS;

  const toggle = useCallback(
    (id: string) => {
      if (chosen.includes(id)) write([...chosen.filter((c) => c !== id), ...waiting]);
      else if (!full) write([...chosen, id, ...waiting]);
    },
    [chosen, full, waiting, write],
  );

  const upload = useCallback(
    async (file: File) => {
      const id = await send(file);
      if (!here.current) return;
      const now = latest.current;
      const taken = [...now.chosen, ...now.waiting];

      if (id && !taken.includes(id) && taken.length < MAX_SELECTED_DOCUMENTS) now.write([...taken, id]);
    },
    [send],
  );

  return { documents, status, chosen, full, toggle, upload, uploading, uploadProgress, uploadName, error, refresh, dismissError };
}

export type StudySources = ReturnType<typeof useStudySources>;
