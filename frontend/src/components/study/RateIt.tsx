import { useRef, useState } from "react";
import { UnauthorizedError, rateStudy } from "../../api";
import { RATING_REASONS, type RatedKind, type Rating, type RatingReason } from "../../services/studyRating";
import { useSignedOut } from "./signedOut";

type Given = { rating: Rating; reason: RatingReason | "" };
const NOTHING: Given = { rating: "", reason: "" };

// Thumbs up or down for a flashcard or an answer. Down offers fixed reasons, which change how the next ones are
// written. Pressing the same thumb again takes the rating back.
export function RateIt({ kind, id }: { kind: RatedKind; id: string }) {
  const [given, setGiven] = useState<Given>(NOTHING);
  const [failed, setFailed] = useState(false);
  const [sending, setSending] = useState(false);
  const busy = useRef(false);
  const signedOut = useSignedOut();

  // One at a time, so the last thing pressed is also the last thing saved
  const send = async (next: Given) => {
    if (busy.current) return;
    const before = given;
    busy.current = true;
    setSending(true);
    setFailed(false);
    setGiven(next);

    try {
      await rateStudy({ kind, id, ...next });
    } catch (e) {
      setGiven(before);
      if (e instanceof UnauthorizedError) signedOut();
      else setFailed(true);
    } finally {
      busy.current = false;
      setSending(false);
    }
  };
  const thumb = (rating: "up" | "down") => void send(given.rating === rating ? NOTHING : { rating, reason: "" });

  return (
    <div className="study-rate">
      <div className="study-rate-row" role="group" aria-label={kind === "card" ? "Rate this flashcard" : "Rate this answer"}>
        <span className="study-muted">{kind === "card" ? "Is this a good card?" : "Was this helpful?"}</span>
        <button type="button" aria-label="Thumbs up" aria-pressed={given.rating === "up"} aria-disabled={sending} onClick={() => thumb("up")}>
          <span aria-hidden="true">👍</span>
        </button>
        <button type="button" aria-label="Thumbs down" aria-pressed={given.rating === "down"} aria-disabled={sending} onClick={() => thumb("down")}>
          <span aria-hidden="true">👎</span>
        </button>
      </div>

      {given.rating === "down" && (
        <div className="study-rate-row" role="group" aria-label="What was wrong?">
          {RATING_REASONS[kind].map(({ value, label }) => (
            <button
              key={value}
              type="button"
              aria-pressed={given.reason === value}
              aria-disabled={sending}
              onClick={() => void send({ rating: "down", reason: given.reason === value ? "" : value })}
            >
              {label}
            </button>
          ))}
        </div>
      )}

      <p className="study-muted" role="status">
        {failed ? "Your rating could not be saved. Please try again."
          : sending || !given.rating ? ""
            : given.rating === "up" ? "Thanks."
              : given.reason ? "Thanks. The next ones will be written with this in mind." : "What was wrong? Pick a reason to improve the next ones."}
      </p>
    </div>
  );
}
