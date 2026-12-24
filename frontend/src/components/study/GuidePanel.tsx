import { makeGuide } from "../../api";
import { useStudyMake } from "../../hooks/useStudyMake";
import type { StudyGuide } from "../../types";
import { SafeMarkdown } from "../SafeMarkdown";

// A summary of the ticked documents: key points with their sources, key terms and questions. It lives as long as
// the page.
export function GuidePanel({ chosen }: { chosen: string[] }) {
  const { made: guide, running, error, make } = useStudyMake<StudyGuide>(
    "The study guide could not be made. Please try again.",
  );
  const none = chosen.length === 0;

  return (
    <div className="study-guide">
      {guide ? (
        <article aria-label="Study guide">
          <p className="study-kicker">From {guide.documentNames.join(", ")}</p>
          {guide.partial && (
            <p className="study-uncovered">
              This guide does not cover all of your notes. For a long document, use Ask for the parts that are missing.
            </p>
          )}
          <SafeMarkdown text={guide.guide} sources={guide.sources} />
        </article>
      ) : (
        <div className="study-hello">
          <h2>Your notes in short</h2>
          <p>
            A study guide of the documents you tick under Sources: the key points, the words to know, and questions to
            check yourself. Every point shows where it is written.
          </p>
        </div>
      )}
      <div className="study-row study-start">
        <button
          type="button"
          className={"study-button" + (guide ? "" : " study-button--main")}
          disabled={none || running}
          onClick={() => void make(() => makeGuide(chosen))}
        >
          {running ? "Writing your study guide…" : guide ? "Make it again" : "Make a study guide"}
        </button>
      </div>
      {none && <p className="study-muted">Tick at least one document first.</p>}
      {running && (
        <p className="study-muted" role="status">
          Reading your notes. This can take a minute.
        </p>
      )}
      {error && (
        <p className="study-error" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}
