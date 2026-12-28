import { useState } from "react";
import { getStudyTopics } from "../../api";
import { useLoad } from "../../hooks/useLoad";
import { localToday } from "../../services/localDay";
import { StudyIcon } from "../Icons";
import { useSignedOut } from "./signedOut";
import { EmptyState, ErrorNote } from "./StudyNotes";

export const NO_TOPIC = "Cards without a topic";

const cards = (count: number) => (count === 1 ? "1 card" : count + " cards");

// How far you are with each topic, the weakest first. Counted by the server from the review schedule, not judged by the AI.
export function TopicList({ version, onReview }: { version: number; onReview: (topic: string, due: number) => void }) {
  const [again, setAgain] = useState(0);
  const load = useLoad("topics:" + again, () => getStudyTopics(localToday()), useSignedOut(), version);

  if (load.status === "loading") return <p className="study-muted">Loading your topics…</p>;
  if (load.status === "error") return <ErrorNote text="Your topics could not be loaded." onRetry={() => setAgain((n) => n + 1)} />;
  if (load.data.length === 0) {
    return (
      <EmptyState icon={<StudyIcon />} title="No topics yet">
        Make flashcards from your notes. Each card has a topic, and you see here how well you know it.
      </EmptyState>
    );
  }

  return (
    <div className="study-list">
      <p className="study-muted">The topics you forget most come first. A card counts as known once it comes back only after 21 days or more.</p>
      <ul>
        {load.data.map((item) => {
          const name = item.topic || NO_TOPIC;

          return (
            <li key={item.topic} className="study-item study-topic">
              <h3>{name}</h3>
              <div className="flash-progress">
                <progress max={item.cards} value={item.known} aria-label={"Known in " + name} />
                <p className="study-muted">{`${item.known} of ${item.cards} known`}</p>
              </div>
              <div className="study-item-foot">
                <span className={"study-due" + (item.due > 0 ? " is-due" : "")}>{item.due > 0 ? cards(item.due) + " due" : "Nothing due"}</span>
                {item.lapses > 0 && <span className="study-muted">{`Forgotten ${item.lapses === 1 ? "once" : item.lapses + " times"}`}</span>}
                {item.due > 0 && (
                  <button type="button" className="study-button" aria-label={"Review " + name} onClick={() => onReview(item.topic, item.due)}>
                    Review
                  </button>
                )}
              </div>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
