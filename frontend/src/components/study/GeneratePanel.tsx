import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { generateCards, getDocuments } from "../../api";
import { localToday } from "../../services/localDay";
import type { DocumentInfo, GenerateResult } from "../../types";

const MIN_COUNT = 1;
const MAX_COUNT = 20;
const DEFAULT_COUNT = 10;

function clampCount(text: string): number {
  const n = Math.floor(Number(text));
  return Number.isFinite(n) && n > 0 ? Math.min(Math.max(n, MIN_COUNT), MAX_COUNT) : DEFAULT_COUNT;
}

// Pick a ready document and make questions from it. The questions are checked against their passage on the
// server; what comes back here is only how many were kept.
export function GeneratePanel({ onGenerated }: { onGenerated: () => void }) {
  const [documents, setDocuments] = useState<DocumentInfo[] | null>(null);
  const [chosen, setChosen] = useState("");
  const [count, setCount] = useState(String(DEFAULT_COUNT));
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<GenerateResult | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let live = true;
    getDocuments()
      .then((list) => live && setDocuments(list.filter((d) => d.status === "ready")))
      .catch(() => live && setDocuments([]));

    return () => {
      live = false;
    };
  }, []);

  const ready = documents ?? [];
  const document = chosen || ready[0]?.id || "";

  const run = async () => {
    if (running || !document) return;
    setRunning(true);
    setError("");
    setResult(null);

    try {
      const made = await generateCards([document], clampCount(count), localToday());
      setResult(made);
      onGenerated();
    } catch (e) {
      setError(e instanceof Error && e.message ? e.message : "Questions could not be made. Please try again.");
    } finally {
      setRunning(false);
    }
  };

  return (
    <section className="study-generate" aria-label="Make questions">
      <h2>Make questions from a document</h2>

      {documents !== null && ready.length === 0 ? (
        <p className="study-note">
          <Link to="/library">Upload a document in the Library</Link>, and once it is ready you can make questions from it.
        </p>
      ) : (
        <div className="study-generate-row">
          <label>
            Document
            <select value={document} onChange={(e) => setChosen(e.target.value)} disabled={running}>
              {ready.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.filename}
                </option>
              ))}
            </select>
          </label>
          <label>
            How many questions
            <input
              type="number"
              min={MIN_COUNT}
              max={MAX_COUNT}
              value={count}
              onChange={(e) => setCount(e.target.value)}
              disabled={running}
            />
          </label>
          <button type="button" className="study-make" disabled={running || !document} onClick={() => void run()}>
            {running ? "Making questions…" : "Make questions"}
          </button>
        </div>
      )}

      {result && (
        <p className="study-note" role="status">
          {result.saved === 0
            ? "No new questions: the ones that fit were already made."
            : result.saved + " new questions from " + result.documentNames.join(", ")}
          {result.skipped > 0 ? " · " + result.skipped + " skipped" : ""}
        </p>
      )}
      {error && (
        <p className="study-error" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}
