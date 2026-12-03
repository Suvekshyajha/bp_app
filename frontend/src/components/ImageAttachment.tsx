import { useEffect, useState, type ReactNode } from "react";
import { fetchOriginal } from "../api";

// The picture sent with a question. Until it has loaded, or if it cannot be
// (deleted, or no original kept), the ordinary file chip stands in.
export function ImageAttachment({
  documentId,
  filename,
  type,
  fallback,
}: {
  documentId: string;
  filename: string;
  type: string;
  fallback: ReactNode;
}) {
  const [url, setUrl] = useState<string | null>(null);
  const [large, setLarge] = useState(false);

  useEffect(() => {
    let made: string | null = null;
    let gone = false;

    fetchOriginal(documentId)
      .then((blob) => {
        if (gone) return;
        made = URL.createObjectURL(new Blob([blob], { type }));
        setUrl(made);
      })
      .catch(() => {}); // the chip stays

    return () => {
      gone = true;
      if (made) URL.revokeObjectURL(made);
    };
  }, [documentId, type]);

  if (!url) return fallback;

  return (
    <li className={"attachment-picture" + (large ? " is-large" : "")}>
      <button
        type="button"
        aria-expanded={large}
        aria-label={(large ? "Shrink " : "Enlarge ") + filename}
        onClick={() => setLarge((value) => !value)}
      >
        <img src={url} alt={filename} onError={() => setUrl(null)} />
      </button>
    </li>
  );
}
